# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)

cmake_minimum_required(VERSION 3.16)
project(kiko_wrt C)
set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)
set(CMAKE_C_EXTENSIONS OFF)

add_subdirectory(libkiko)

add_executable(kiko-wrt src/main.c)
target_link_libraries(kiko-wrt PRIVATE kiko)
target_compile_options(kiko-wrt PRIVATE -Wall -Wextra -Wpedantic)
