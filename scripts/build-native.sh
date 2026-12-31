#!/bin/sh
set -eu
rustc --edition 2021 --crate-type cdylib -C opt-level=3 -C strip=symbols native/lib.rs -o libwhittle.so
