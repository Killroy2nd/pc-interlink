// SPDX-License-Identifier: GPL-3.0-or-later
//! Finding each other in the home network by mDNS. Announces no name, only a tag; name and
//! fingerprint only while the page for linking another PC is open.
use crate::hub::Hub;
use crate::identity::Fp;
use crate::near::Found;
use base64::{Engine, engine::general_purpose::URL_SAFE_NO_PAD as B64};
use mdns_sd::{ResolvedService, ServiceDaemon, ServiceEvent, ServiceInfo};
use std::net::SocketAddr;
use std::sync::Arc;
use tokio::task::AbortHandle;

pub const SERVICE: &str = "_pcinterlink._tcp.local.";
pub const OPEN: &str = "_pcinterlink-new._tcp.local.";

/// Searches and announces until it is dropped.
pub struct Finder(ServiceDaemon, String, [AbortHandle; 2]);
impl Drop for Finder {
    fn drop(&mut self) {
        self.2.iter().for_each(|t| t.abort());
        let _ = self.0.unregister(&self.1);
        let _ = self.0.unregister(&self.1.replace(SERVICE, OPEN));
        let _ = self.0.shutdown();
    }
}

pub fn start(hub: &Arc<Hub>) -> Result<Finder, mdns_sd::Error> {
    let d = ServiceDaemon::new()?;
    let tag = hub.me.fp.tag();
    let info = ServiceInfo::new(SERVICE, &tag, &format!("{tag}.local."), "", hub.port(), &[("v", "1")][..])?;
    d.register(info.enable_addr_auto())?;
    let found = d.browse(SERVICE)?;
    let h = hub.clone();
    let known = tokio::spawn(async move {
        while let Ok(e) = found.recv_async().await {
            let ServiceEvent::ServiceResolved(i) = e else { continue };
            let tag = tag_of(i.get_fullname());
            let known = h.look(|s| s.peers.iter().filter_map(|p| Fp::parse(&p.fp)).find(|f| f.tag() == tag));
            if let Some(p) = known {
                h.found(p, addresses(&i));
            }
        }
    })
    .abort_handle();
    let open = tokio::spawn(near(hub.clone(), d.clone())).abort_handle();
    Ok(Finder(d, format!("{tag}.{SERVICE}"), [known, open]))
}

fn tag_of(name: &str) -> String {
    name.split('.').next().unwrap_or("").to_string()
}
fn addresses(i: &ResolvedService) -> Vec<SocketAddr> {
    let mut at: Vec<_> = i
        .get_addresses()
        .iter()
        .map(|a| a.to_ip_addr())
        .filter(|a| !matches!(a, std::net::IpAddr::V6(v) if v.is_unicast_link_local()))
        .map(|a| SocketAddr::new(a, i.get_port()))
        .collect();
    at.sort();
    at.truncate(8);
    at
}

/// As long as the page is open: say who we are, and listen for others who do.
async fn near(hub: Arc<Hub>, d: ServiceDaemon) {
    let me = hub.me.fp.tag();
    loop {
        if !hub.near_open() {
            hub.near.change.notified().await;
            continue;
        }
        hub.near_forget();
        let (name, kind) = hub.look(|s| (s.name.clone(), s.kind.clone()));
        let f = B64.encode(hub.me.fp.0);
        let say = [("v", "1"), ("f", &f), ("n", &name), ("k", &kind)];
        let info = ServiceInfo::new(OPEN, &me, &format!("{me}.local."), "", hub.port(), &say[..]);
        let Ok(found) = info.and_then(|i| d.register(i.enable_addr_auto())).and_then(|_| d.browse(OPEN)) else {
            eprintln!("cannot announce this device");
            hub.near.change.notified().await;
            continue;
        };
        while let Some(left) = hub.near_left().filter(|l| !l.is_zero()) {
            tokio::select! {
                e = found.recv_async() => match e {
                    Ok(ServiceEvent::ServiceResolved(i)) => {
                        let text = |k: &str| i.get_property_val_str(k).unwrap_or("").to_string();
                        let fp = B64.decode(text("f")).ok().and_then(|f| f.try_into().ok()).map(Fp);
                        if let Some(fp) = fp.filter(|_| text("v") == "1") {
                            let kind = Some(text("k")).filter(|k| k == "deck").unwrap_or("pc".into());
                            hub.near_seen(&tag_of(i.get_fullname()), Some(Found { fp, name: crate::names::device(&text("n"), "A PC"), kind, at: addresses(&i) }));
                        }
                    }
                    Ok(ServiceEvent::ServiceRemoved(_, n)) => hub.near_seen(&tag_of(&n), None),
                    Ok(_) => {}
                    Err(_) => break,
                },
                _ = hub.near.change.notified() => {}
                _ = tokio::time::sleep(left) => {}
            }
        }
        let _ = d.stop_browse(OPEN);
        let _ = d.unregister(&format!("{me}.{OPEN}"));
    }
}
