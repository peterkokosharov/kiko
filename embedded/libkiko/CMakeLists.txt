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

find_package(PkgConfig QUIET)
set(KIKO_HAVE_JSONC OFF)
if(PKG_CONFIG_FOUND)
  pkg_check_modules(JSONC QUIET json-c)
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
  src/http1.c
  src/http_client.c
)

if(JSONC_FOUND)
  target_sources(kiko PRIVATE src/json.c)
  target_include_directories(kiko PRIVATE ${JSONC_INCLUDE_DIRS})
  target_link_libraries(kiko PUBLIC ${JSONC_LINK_LIBRARIES})
  target_compile_definitions(kiko PUBLIC KIKO_HAVE_JSONC=1)
  set(KIKO_HAVE_JSONC ON)
else()
  message(STATUS "json-c not found; building without JSON module")
endif()

target_include_directories(kiko PUBLIC
  ${CMAKE_CURRENT_SOURCE_DIR}/include
)

target_compile_options(kiko PRIVATE -Wall -Wextra -Wpedantic)

enable_testing()
add_subdirectory(tests)
