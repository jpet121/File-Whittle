@echo off
rustc --edition 2021 --crate-type cdylib -C opt-level=3 -C target-feature=+crt-static native\lib.rs -o whittle.dll
exit /b %errorlevel%
