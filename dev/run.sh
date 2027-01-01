#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# heavy work only like this: first to go if memory runs out, low priority, capped (where systemd can do that)
T=$(dirname "$(dirname "$(readlink -f "$0")")")/tools
[ -d "$T/cargo" ] && export RUSTUP_HOME=$T/rustup CARGO_HOME=$T/cargo PATH=$T/cargo/bin:$PATH
export CARGO_BUILD_JOBS=${CARGO_BUILD_JOBS:-2}
systemd-run --user --scope -q true 2> /dev/null && exec systemd-run --user --scope -q -p MemoryMax=3G -p MemorySwapMax=512M choom -n 1000 -- nice -n 15 "$@"
exec nice -n 15 "$@"
