# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# LLM: Nemotron 3 Ultra, claude-sonnet-5-5
# kiko TDE Panel Applet - CMake Build Configuration

cmake_minimum_required(VERSION 3.10)
project(kiko-tde-applet LANGUAGES CXX C)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

# TDE/R14 paths - Q4OS installs TQt3 headers in /usr/include/tqt3, libs in /usr/lib/x86_64-linux-gnu
set(TDE_PREFIX "/opt/trinity" CACHE PATH "TDE installation prefix")
set(TQT_INCLUDE_DIRS "/usr/include/tqt3" CACHE PATH "TQt3 include dirs")
set(TQT_COMPAT_INCLUDE_DIRS "${CMAKE_CURRENT_SOURCE_DIR}/compat_headers" CACHE PATH "TQt3 compat headers (tq* symlinks)")
set(TQT_LIB_DIRS "/usr/lib/x86_64-linux-gnu" CACHE PATH "TQt3 lib dirs")
set(TDE_INCLUDE_DIRS "${TDE_PREFIX}/include" CACHE PATH "TDE include dirs")
set(TDE_LIB_DIRS "${TDE_PREFIX}/lib" CACHE PATH "TDE lib dirs")

# Find TQt (TDE's Qt3 fork) - headers in /usr/include/tqt3, libs in /usr/lib/x86_64-linux-gnu
find_path(TQT_QT_H "ntqglobal.h" PATHS ${TQT_INCLUDE_DIRS} NO_DEFAULT_PATH)
find_library(TQT_LIBRARY tqt-mt PATHS ${TQT_LIB_DIRS} NO_DEFAULT_PATH)

# Find SQLite
find_library(SQLITE3_LIB sqlite3 PATHS /usr/lib/x86_64-linux-gnu /usr/lib /usr/local/lib)

if(NOT SQLITE3_LIB)
    message(FATAL_ERROR "SQLite3 library not found. Install: libsqlite3-dev")
endif()

# Find TDE libraries - headers may be in tdebase-trinity-dev package
find_path(TDE_KAPP_H "kapp.h" PATHS ${TDE_INCLUDE_DIRS} /usr/include NO_DEFAULT_PATH)
find_path(TDE_KPANELAPPLET_H "kpanelapplet.h" PATHS ${TDE_INCLUDE_DIRS} /usr/include NO_DEFAULT_PATH)
find_library(TDE_TDECORE_LIB tdecore PATHS ${TDE_LIB_DIRS} NO_DEFAULT_PATH)
find_library(TDE_TDEUI_LIB tdeui PATHS ${TDE_LIB_DIRS} NO_DEFAULT_PATH)
find_library(TDE_TDEIO_LIB tdeio PATHS ${TDE_LIB_DIRS} NO_DEFAULT_PATH)
if(NOT TDE_TDEIO_LIB)
    set(TDE_TDEIO_LIB tdeio)
endif()

# GLib for process implementation
find_package(PkgConfig REQUIRED)
pkg_check_modules(GLIB2 REQUIRED glib-2.0)

if(NOT TQT_QT_H OR NOT TQT_LIBRARY)
    message(FATAL_ERROR "TQt development headers/libs not found. Install: libtqt3-mt-dev")
endif()

if(NOT TDE_KAPP_H OR NOT TDE_KPANELAPPLET_H OR NOT TDE_TDECORE_LIB OR NOT TDE_TDEUI_LIB)
    message(WARNING "TDE development headers/libs not fully found. Install: tdelibs14-trinity-dev tdebase-trinity-dev")
    message(WARNING "TDE_KAPP_H: ${TDE_KAPP_H}")
    message(WARNING "TDE_KPANELAPPLET_H: ${TDE_KPANELAPPLET_H}")
    message(WARNING "TDE_TDECORE_LIB: ${TDE_TDECORE_LIB}")
    message(WARNING "TDE_TDEUI_LIB: ${TDE_TDEUI_LIB}")
endif()

message(STATUS "TDE prefix: ${TDE_PREFIX}")
message(STATUS "TQt includes: ${TQT_INCLUDE_DIRS}")
message(STATUS "TDE includes: ${TDE_INCLUDE_DIRS}")
message(STATUS "TDE libs: ${TDE_LIB_DIRS}")
message(STATUS "GLib includes: ${GLIB2_INCLUDE_DIRS}")

include_directories(${TQT_COMPAT_INCLUDE_DIRS} ${TQT_INCLUDE_DIRS} ${TDE_INCLUDE_DIRS} ${GLIB2_INCLUDE_DIRS} ${CMAKE_CURRENT_SOURCE_DIR}/src ${CMAKE_CURRENT_BINARY_DIR})

# Find Qt3/TQt3 moc
find_program(TQT_MOC tqmoc NAMES moc PATHS /opt/trinity/bin /usr/lib/tqt3/bin /usr/bin)

# Applet library (loaded by kicker) - with MOC handling
set(APPLET_HEADERS src/kiko_applet.h src/kiko_process.h src/kiko_log_panel.h src/kiko_models_panel.h src/kiko_model_dialog.h)
set(APPLET_SOURCES src/kiko_applet.cpp src/kiko_process.cpp src/kiko_log_panel.cpp src/kiko_models_panel.cpp src/kiko_model_dialog.cpp)

# The shared C core of the native trays (tray/common): the "Edit models" window uses its presenter (management API
# calls, polling merge, save plan, token handling) - only the TQt3 window is written here.
set(KT_COMMON "${CMAKE_CURRENT_SOURCE_DIR}/../common")
set(KT_CJSON  "${KT_COMMON}/third_party/cjson")
find_package(Threads REQUIRED)
add_library(kt_core STATIC
    ${KT_COMMON}/kt_util.c ${KT_COMMON}/kt_json.c ${KT_COMMON}/kt_http.c ${KT_COMMON}/kt_mask.c
    ${KT_COMMON}/kt_thread.c ${KT_COMMON}/kt_dialog.c ${KT_COMMON}/kt_ini.c ${KT_COMMON}/kt_icon.c
    ${KT_COMMON}/kt_edit.c ${KT_COMMON}/kt_presenter.c
    ${KT_COMMON}/kt_model_ops.c ${KT_COMMON}/kt_model_form.c ${KT_COMMON}/kt_backend_form.c ${KT_COMMON}/kt_backend_body.c ${KT_COMMON}/kt_backend_ops.c ${KT_COMMON}/kt_exchange.c
    ${KT_CJSON}/cJSON.c)
set_target_properties(kt_core PROPERTIES POSITION_INDEPENDENT_CODE ON C_STANDARD 11 C_EXTENSIONS ON)
target_include_directories(kt_core PUBLIC ${KT_COMMON} ${KT_CJSON})
target_compile_definitions(kt_core PUBLIC KT_VERSION="tqt3")
target_link_libraries(kt_core PUBLIC Threads::Threads m)

# TDE applets don't use "lib" prefix - set output name explicitly
set(CMAKE_SHARED_MODULE_PREFIX "")
set(CMAKE_SHARED_MODULE_SUFFIX ".so")

if(TQT_MOC)
    # Generate MOC files manually for both classes with TQ_OBJECT
    add_custom_command(
        OUTPUT ${CMAKE_CURRENT_BINARY_DIR}/moc_kiko_applet.cpp
        COMMAND ${TQT_MOC} ${CMAKE_CURRENT_SOURCE_DIR}/src/kiko_applet.h -o ${CMAKE_CURRENT_BINARY_DIR}/moc_kiko_applet.cpp
        DEPENDS ${CMAKE_CURRENT_SOURCE_DIR}/src/kiko_applet.h
        COMMENT "Running TQt3 moc on kiko_applet.h"
    )
    add_custom_command(
        OUTPUT ${CMAKE_CURRENT_BINARY_DIR}/moc_kiko_process.cpp
        COMMAND ${TQT_MOC} ${CMAKE_CURRENT_SOURCE_DIR}/src/kiko_process.h -o ${CMAKE_CURRENT_BINARY_DIR}/moc_kiko_process.cpp
        DEPENDS ${CMAKE_CURRENT_SOURCE_DIR}/src/kiko_process.h
        COMMENT "Running TQt3 moc on kiko_process.h"
    )
    add_custom_command(
        OUTPUT ${CMAKE_CURRENT_BINARY_DIR}/moc_kiko_log_panel.cpp
        COMMAND ${TQT_MOC} ${CMAKE_CURRENT_SOURCE_DIR}/src/kiko_log_panel.h -o ${CMAKE_CURRENT_BINARY_DIR}/moc_kiko_log_panel.cpp
        DEPENDS ${CMAKE_CURRENT_SOURCE_DIR}/src/kiko_log_panel.h
        COMMENT "Running TQt3 moc on kiko_log_panel.h"
    )
    add_custom_command(
        OUTPUT ${CMAKE_CURRENT_BINARY_DIR}/moc_kiko_models_panel.cpp
        COMMAND ${TQT_MOC} ${CMAKE_CURRENT_SOURCE_DIR}/src/kiko_models_panel.h -o ${CMAKE_CURRENT_BINARY_DIR}/moc_kiko_models_panel.cpp
        DEPENDS ${CMAKE_CURRENT_SOURCE_DIR}/src/kiko_models_panel.h
        COMMENT "Running TQt3 moc on kiko_models_panel.h"
    )
    add_custom_command(
        OUTPUT ${CMAKE_CURRENT_BINARY_DIR}/moc_kiko_model_dialog.cpp
        COMMAND ${TQT_MOC} ${CMAKE_CURRENT_SOURCE_DIR}/src/kiko_model_dialog.h -o ${CMAKE_CURRENT_BINARY_DIR}/moc_kiko_model_dialog.cpp
        DEPENDS ${CMAKE_CURRENT_SOURCE_DIR}/src/kiko_model_dialog.h
        COMMENT "Running TQt3 moc on kiko_model_dialog.h"
    )
    add_library(kiko_applet MODULE
        ${APPLET_SOURCES}
        ${CMAKE_CURRENT_BINARY_DIR}/moc_kiko_models_panel.cpp
        ${CMAKE_CURRENT_BINARY_DIR}/moc_kiko_model_dialog.cpp
        ${CMAKE_CURRENT_BINARY_DIR}/moc_kiko_applet.cpp
        ${CMAKE_CURRENT_BINARY_DIR}/moc_kiko_process.cpp
        ${CMAKE_CURRENT_BINARY_DIR}/moc_kiko_log_panel.cpp
    )
    # Force output name without "lib" prefix
    set_target_properties(kiko_applet PROPERTIES
        OUTPUT_NAME "kiko_applet"
        PREFIX ""
        SUFFIX ".so"
    )
else()
    message(FATAL_ERROR "TQt3 moc (tqmoc) not found. Install tqt3-dev-tools")
endif()

target_link_libraries(kiko_applet
    kt_core
    ${TQT_LIBRARY}
    ${TDE_TDECORE_LIB}
    ${TDE_TDEUI_LIB}
    ${TDE_TDEIO_LIB}
    ${GLIB2_LIBRARIES}
    ${SQLITE3_LIB}
)

# Export symbols for tdeinit mechanism
target_compile_definitions(kiko_applet PRIVATE
    MAKE_KIKO_APPLET_LIB
)

# Install applet .so to TDE applet dir
install(TARGETS kiko_applet
    LIBRARY DESTINATION ${TDE_PREFIX}/lib/trinity
)

# Install .desktop file
install(FILES kiko-applet.desktop
    DESTINATION ${TDE_PREFIX}/share/apps/kicker/applets
)

# Install icons
install(FILES
    icons/Kiko_idle.png
    icons/Kiko_running.png
    icons/Kiko_error.png
    icons/Kiko_stopped.png
    DESTINATION ${TDE_PREFIX}/share/icons/hicolor/22x22/apps
)