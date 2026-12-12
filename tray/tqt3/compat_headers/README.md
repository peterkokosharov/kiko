# tray/tqt3/compat_headers

326 generated one-line forwarding headers: `tqfoo.h` includes the TQt3 header `ntqfoo.h`, so the sources can use the
`tq*` names. Used through `TQT_COMPAT_INCLUDE_DIRS` in `../CMakeLists.txt` and `../tests/CMakeLists.txt`.
Do not edit by hand and do not review file by file. Green: the applet compiles. Red: a missing `tq*.h` means add the
same one-line forwarder (see any existing file) or install the TQt3 dev package.
