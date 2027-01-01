// SPDX-License-Identifier: GPL-3.0-or-later
//! Who this device is: one certificate, made once. And TLS set up so that only
//! the fingerprint counts. All cryptography is done by rustls, aws-lc and rcgen.
use rustls::client::danger::{HandshakeSignatureValid, ServerCertVerified, ServerCertVerifier};
use rustls::crypto::{CryptoProvider, verify_tls13_signature};
use rustls::pki_types::{CertificateDer, PrivateKeyDer, PrivatePkcs8KeyDer, ServerName, UnixTime};
use rustls::server::danger::{ClientCertVerified, ClientCertVerifier};
use rustls::{
    CertificateError, ClientConfig, DigitallySignedStruct, DistinguishedName, Error, ServerConfig, SignatureScheme,
};
use sha2::{Digest, Sha256};
use std::fmt;
use std::io::{self, Write};
use std::os::unix::fs::OpenOptionsExt;
use std::path::Path;
use std::sync::Arc;

pub const ALPN: &[u8] = b"pcinterlink/1";

/// SHA-256 of a device's certificate. This *is* the device.
#[derive(Clone, Copy, PartialEq, Eq, Hash, PartialOrd, Ord)]
pub struct Fp(pub [u8; 32]);

impl Fp {
    pub fn of(cert: &[u8]) -> Fp {
        Fp(Sha256::digest(cert).into())
    }
    pub fn hex(&self) -> String {
        hex::encode(self.0)
    }
    pub fn parse(s: &str) -> Option<Fp> {
        let mut f = [0; 32];
        hex::decode_to_slice(s, &mut f).ok()?;
        Some(Fp(f))
    }
    /// What is announced in the network instead of a name.
    pub fn tag(&self) -> String {
        let h = Sha256::new().chain_update(b"pcinterlink tag").chain_update(self.0).finalize();
        hex::encode(&h[..8])
    }
}
impl fmt::Debug for Fp {
    fn fmt(&self, f: &mut fmt::Formatter) -> fmt::Result {
        f.write_str(&self.hex()[..8])
    }
}

pub struct Identity {
    cert: CertificateDer<'static>,
    key: PrivatePkcs8KeyDer<'static>,
    pub fp: Fp,
}

impl Identity {
    /// Reads the identity from `dir`, or makes it at the first start.
    pub fn load(dir: &Path) -> io::Result<Identity> {
        let (c, k) = (dir.join("cert.der"), dir.join("key.der"));
        if !c.exists() && !k.exists() {
            let made = (|| {
                let key = rcgen::KeyPair::generate_for(&rcgen::PKCS_ECDSA_P256_SHA256)?;
                let mut p = rcgen::CertificateParams::default();
                p.distinguished_name = rcgen::DistinguishedName::new();
                p.distinguished_name.push(rcgen::DnType::CommonName, "pcinterlink");
                Ok::<_, rcgen::Error>((p.self_signed(&key)?.der().to_vec(), key.serialize_der()))
            })()
            .map_err(io::Error::other)?;
            // the key first: a certificate without its key must never be found
            write_private(&k, &made.1)?;
            write_private(&c, &made.0)?;
        }
        let cert = CertificateDer::from(std::fs::read(&c)?);
        let key = PrivatePkcs8KeyDer::from(std::fs::read(&k)?);
        let fp = Fp::of(&cert);
        Ok(Identity { cert, key, fp })
    }

    pub fn server(&self) -> Result<ServerConfig, Error> {
        let p = provider();
        let mut c = ServerConfig::builder_with_provider(p.clone())
            .with_protocol_versions(&[&rustls::version::TLS13])?
            .with_client_cert_verifier(Arc::new(Anyone(p)))
            .with_single_cert(vec![self.cert.clone()], PrivateKeyDer::Pkcs8(self.key.clone_key()))?;
        c.alpn_protocols = vec![ALPN.to_vec()];
        c.send_tls13_tickets = 0; // every start is a full one, with both certificates
        Ok(c)
    }

    /// For calling a device whose fingerprint is known. None: only for pairing with an address that
    /// somebody typed; who answers is then settled by the number on both screens.
    pub fn client(&self, expect: Option<Fp>) -> Result<ClientConfig, Error> {
        let p = provider();
        let mut c = ClientConfig::builder_with_provider(p.clone())
            .with_protocol_versions(&[&rustls::version::TLS13])?
            .dangerous()
            .with_custom_certificate_verifier(Arc::new(Only(expect, p)))
            .with_client_auth_cert(vec![self.cert.clone()], PrivateKeyDer::Pkcs8(self.key.clone_key()))?;
        c.alpn_protocols = vec![ALPN.to_vec()];
        c.resumption = rustls::client::Resumption::disabled();
        Ok(c)
    }
}

fn provider() -> Arc<CryptoProvider> {
    Arc::new(rustls::crypto::aws_lc_rs::default_provider())
}

/// Written beside, then moved into place; readable only by its owner.
pub fn write_private(to: &Path, data: &[u8]) -> io::Result<()> {
    let tmp = to.with_extension("new");
    let _ = std::fs::remove_file(&tmp);
    let mut f = std::fs::OpenOptions::new().write(true).create_new(true).mode(0o600).open(&tmp)?;
    f.write_all(data)?;
    f.sync_all()?;
    std::fs::rename(&tmp, to)?;
    if let Some(d) = to.parent() {
        std::fs::File::open(d)?.sync_all()?;
    }
    Ok(())
}

/// The called side: any certificate may come in, but its owner must hold the key
/// (the signature is checked). Who it is, is decided afterwards by fingerprint.
#[derive(Debug)]
struct Anyone(Arc<CryptoProvider>);

/// The calling side: exactly one certificate is right (None: see `client`).
#[derive(Debug)]
struct Only(Option<Fp>, Arc<CryptoProvider>);

fn no_tls12() -> Result<HandshakeSignatureValid, Error> {
    Err(Error::General("only TLS 1.3".into()))
}

impl ClientCertVerifier for Anyone {
    fn root_hint_subjects(&self) -> &[DistinguishedName] {
        &[]
    }
    fn verify_client_cert(
        &self,
        _: &CertificateDer<'_>,
        _: &[CertificateDer<'_>],
        _: UnixTime,
    ) -> Result<ClientCertVerified, Error> {
        Ok(ClientCertVerified::assertion())
    }
    fn verify_tls12_signature(
        &self,
        _: &[u8],
        _: &CertificateDer<'_>,
        _: &DigitallySignedStruct,
    ) -> Result<HandshakeSignatureValid, Error> {
        no_tls12()
    }
    fn verify_tls13_signature(
        &self,
        m: &[u8],
        c: &CertificateDer<'_>,
        d: &DigitallySignedStruct,
    ) -> Result<HandshakeSignatureValid, Error> {
        verify_tls13_signature(m, c, d, &self.0.signature_verification_algorithms)
    }
    fn supported_verify_schemes(&self) -> Vec<SignatureScheme> {
        self.0.signature_verification_algorithms.supported_schemes()
    }
}

impl ServerCertVerifier for Only {
    fn verify_server_cert(
        &self,
        c: &CertificateDer<'_>,
        _: &[CertificateDer<'_>],
        _: &ServerName<'_>,
        _: &[u8],
        _: UnixTime,
    ) -> Result<ServerCertVerified, Error> {
        if self.0.is_none_or(|f| f == Fp::of(c)) {
            Ok(ServerCertVerified::assertion())
        } else {
            Err(Error::InvalidCertificate(CertificateError::ApplicationVerificationFailure))
        }
    }
    fn verify_tls12_signature(
        &self,
        _: &[u8],
        _: &CertificateDer<'_>,
        _: &DigitallySignedStruct,
    ) -> Result<HandshakeSignatureValid, Error> {
        no_tls12()
    }
    fn verify_tls13_signature(
        &self,
        m: &[u8],
        c: &CertificateDer<'_>,
        d: &DigitallySignedStruct,
    ) -> Result<HandshakeSignatureValid, Error> {
        verify_tls13_signature(m, c, d, &self.1.signature_verification_algorithms)
    }
    fn supported_verify_schemes(&self) -> Vec<SignatureScheme> {
        self.1.signature_verification_algorithms.supported_schemes()
    }
}
