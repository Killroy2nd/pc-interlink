// SPDX-License-Identifier: GPL-3.0-or-later
//! Finding each other in the home network by mDNS. Announces no name, only a tag.
use crate::hub::Hub;
use crate::identity::Fp;
use mdns_sd::{ServiceDaemon, ServiceEvent, ServiceInfo};
use std::net::SocketAddr;
use std::sync::Arc;

pub const SERVICE: &str = "_pcinterlink._tcp.local.";

pub fn start(hub: &Arc<Hub>) -> Result<(), mdns_sd::Error> {
    let d = ServiceDaemon::new()?;
    let tag = hub.me.fp.tag();
    let info = ServiceInfo::new(SERVICE, &tag, &format!("{tag}.local."), "", hub.port(), &[("v", "1")][..])?;
    d.register(info.enable_addr_auto())?;
    let found = d.browse(SERVICE)?;
    let hub = hub.clone();
    tokio::spawn(async move {
        let _keep = d;
        while let Ok(e) = found.recv_async().await {
            let ServiceEvent::ServiceResolved(i) = e else { continue };
            let tag = i.get_fullname().split('.').next().unwrap_or("").to_string();
            let known = hub.look(|s| s.peers.iter().filter_map(|p| Fp::parse(&p.fp)).find(|f| f.tag() == tag));
            if let Some(p) = known {
                let mut at: Vec<_> = i
                    .get_addresses()
                    .iter()
                    .map(|a| a.to_ip_addr())
                    .filter(|a| !matches!(a, std::net::IpAddr::V6(v) if v.is_unicast_link_local()))
                    .map(|a| SocketAddr::new(a, i.get_port()))
                    .collect();
                at.sort();
                hub.found(p, at);
            }
        }
    });
    Ok(())
}
