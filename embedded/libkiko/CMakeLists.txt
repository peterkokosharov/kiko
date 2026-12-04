# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)

cmake_minimum_required(VERSION 3.16)
project(libkiko C)
set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)
set(CMAKE_C_EXTENSIONS OFF)

if(NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE Debug)
endif()

add_library(kiko
  src/buf.c
  src/str.c
  src/sse.c
  src/tokens.c
  src/posix.c
  src/keystore.c
  src/retry.c
  src/log.c
)

target_include_directories(kiko PUBLIC
  ${CMAKE_CURRENT_SOURCE_DIR}/include
)

target_compile_options(kiko PRIVATE -Wall -Wextra -Wpedantic)

enable_testing()
add_subdirectory(tests)
