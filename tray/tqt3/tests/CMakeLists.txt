# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# LLM: Nemotron 3 Ultra
# kiko-tqt3 Tests - CMake Build Configuration

cmake_minimum_required(VERSION 3.10)
project(kiko-tqt3-tests LANGUAGES CXX C)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

# TDE/R14 paths - Q4OS installs TQt3 headers in /usr/include/tqt3
set(TQT_INCLUDE_DIRS "/usr/include/tqt3" CACHE PATH "TQt3 include dirs")
set(TQT_COMPAT_INCLUDE_DIRS "${CMAKE_CURRENT_SOURCE_DIR}/../compat_headers" CACHE PATH "TQt3 compat headers")
set(TQT_LIB_DIRS "/usr/lib/x86_64-linux-gnu" CACHE PATH "TQt3 lib dirs")
set(TDE_INCLUDE_DIRS "/opt/trinity/include" CACHE PATH "TDE include dirs")
set(TDE_LIB_DIRS "/opt/trinity/lib" CACHE PATH "TDE lib dirs")

find_path(TQT_QT_H "ntqglobal.h" PATHS ${TQT_INCLUDE_DIRS} NO_DEFAULT_PATH)
find_library(TQT_LIBRARY tqt-mt PATHS ${TQT_LIB_DIRS} NO_DEFAULT_PATH)
find_path(TDE_KAPP_H "kapp.h" PATHS ${TDE_INCLUDE_DIRS} /usr/include NO_DEFAULT_PATH)
find_library(TDE_TDECORE_LIB tdecore PATHS ${TDE_LIB_DIRS} NO_DEFAULT_PATH)
find_library(TDE_TDEUI_LIB tdeui PATHS ${TDE_LIB_DIRS} NO_DEFAULT_PATH)

find_library(SQLITE3_LIB sqlite3 PATHS /usr/lib/x86_64-linux-gnu /usr/lib /usr/local/lib)
if(NOT SQLITE3_LIB)
    message(FATAL_ERROR "libsqlite3 not found")
endif()

if(NOT TQT_QT_H OR NOT TQT_LIBRARY)
    message(FATAL_ERROR "TQt development headers/libs not found. Install: libtqt3-mt-dev")
endif()

# GLib for process implementation
find_package(PkgConfig REQUIRED)
pkg_check_modules(GLIB2 REQUIRED glib-2.0)

# Find Qt3/TQt3 moc
find_program(TQT_MOC tqmoc NAMES moc PATHS /opt/trinity/bin /usr/lib/tqt3/bin /usr/bin)

# Process library (standalone, no TDE deps)
add_library(kiko_process STATIC
    ../src/kiko_process.cpp
)

target_include_directories(kiko_process PUBLIC
    ${GLIB2_INCLUDE_DIRS}
    ${CMAKE_CURRENT_SOURCE_DIR}/../src
)

target_link_libraries(kiko_process
    ${GLIB2_LIBRARIES}
)

# Test runner library
add_library(test_runner STATIC
    test_runner.cpp
)

target_include_directories(test_runner PUBLIC
    ${TQT_COMPAT_INCLUDE_DIRS}
    ${TQT_INCLUDE_DIRS}
    ${TDE_INCLUDE_DIRS}
    ${CMAKE_CURRENT_SOURCE_DIR}
)

target_link_libraries(test_runner
    ${TQT_LIBRARY}
    ${TDE_TDECORE_LIB}
    ${TDE_TDEUI_LIB}
)

# Main test executable with main()
add_executable(run_tests
    test_main.cpp
    test_state_machine.cpp
    ../src/kiko_process.cpp
    test_runner.cpp
)

# Test executable for KikoLogPanel
add_executable(test_log_panel
    test_log_panel.cpp
    ../src/kiko_log_panel.cpp
)

target_include_directories(test_log_panel PRIVATE
    ${TQT_COMPAT_INCLUDE_DIRS}
    ${TQT_INCLUDE_DIRS}
    ${TDE_INCLUDE_DIRS}
    ${GLIB2_INCLUDE_DIRS}
    ${CMAKE_CURRENT_SOURCE_DIR}
    ${CMAKE_CURRENT_SOURCE_DIR}/../src
)

target_link_libraries(test_log_panel
    ${TQT_LIBRARY}
    ${TDE_TDECORE_LIB}
    ${TDE_TDEUI_LIB}
    ${SQLITE3_LIB}
)

target_include_directories(run_tests PRIVATE
    ${TQT_COMPAT_INCLUDE_DIRS}
    ${TQT_INCLUDE_DIRS}
    ${TDE_INCLUDE_DIRS}
    ${GLIB2_INCLUDE_DIRS}
    ${CMAKE_CURRENT_SOURCE_DIR}
    ${CMAKE_CURRENT_SOURCE_DIR}/../src
)

target_link_libraries(run_tests
    ${TQT_LIBRARY}
    ${TDE_TDECORE_LIB}
    ${TDE_TDEUI_LIB}
    ${GLIB2_LIBRARIES}
)

# MOC for test runner if needed
if(TQT_MOC)
    # test_runner.h doesn't have Q_OBJECT, so no MOC needed
endif()

# Models panel smoke test (requires common core + TQt)
set(KT_COMMON "${CMAKE_CURRENT_SOURCE_DIR}/../../common")
set(KT_CJSON  "${KT_COMMON}/third_party/cjson")
find_package(Threads REQUIRED)
add_library(kt_core_test STATIC
    ${KT_COMMON}/kt_util.c ${KT_COMMON}/kt_json.c ${KT_COMMON}/kt_http.c ${KT_COMMON}/kt_mask.c
    ${KT_COMMON}/kt_thread.c ${KT_COMMON}/kt_dialog.c ${KT_COMMON}/kt_ini.c ${KT_COMMON}/kt_icon.c
    ${KT_COMMON}/kt_edit.c ${KT_COMMON}/kt_presenter.c
    ${KT_COMMON}/kt_model_ops.c ${KT_COMMON}/kt_model_form.c ${KT_COMMON}/kt_backend_form.c ${KT_COMMON}/kt_backend_body.c ${KT_COMMON}/kt_backend_ops.c ${KT_COMMON}/kt_exchange.c
    ${KT_CJSON}/cJSON.c)
set_target_properties(kt_core_test PROPERTIES POSITION_INDEPENDENT_CODE ON C_STANDARD 11 C_EXTENSIONS ON)
target_include_directories(kt_core_test PUBLIC ${KT_COMMON} ${KT_CJSON})
target_compile_definitions(kt_core_test PUBLIC KT_VERSION="tqt3-test")
target_link_libraries(kt_core_test PUBLIC Threads::Threads m)

if(TQT_MOC)
    add_custom_command(
        OUTPUT ${CMAKE_CURRENT_BINARY_DIR}/moc_kiko_models_panel.cpp
        COMMAND ${TQT_MOC} ${CMAKE_CURRENT_SOURCE_DIR}/../src/kiko_models_panel.h -o ${CMAKE_CURRENT_BINARY_DIR}/moc_kiko_models_panel.cpp
        DEPENDS ${CMAKE_CURRENT_SOURCE_DIR}/../src/kiko_models_panel.h
        COMMENT "Running TQt3 moc on kiko_models_panel.h (tests)"
    )
endif()

add_executable(test_models_panel
    test_models_panel.cpp
    ../src/kiko_models_panel.cpp
    ${CMAKE_CURRENT_BINARY_DIR}/moc_kiko_models_panel.cpp
    test_runner.cpp
)

target_include_directories(test_models_panel PRIVATE
    ${TQT_COMPAT_INCLUDE_DIRS}
    ${TQT_INCLUDE_DIRS}
    ${TDE_INCLUDE_DIRS}
    ${GLIB2_INCLUDE_DIRS}
    ${CMAKE_CURRENT_SOURCE_DIR}
    ${CMAKE_CURRENT_SOURCE_DIR}/../src
    ${KT_COMMON}
    ${KT_CJSON}
)

target_link_libraries(test_models_panel
    kt_core_test
    ${TQT_LIBRARY}
    ${TDE_TDECORE_LIB}
    ${TDE_TDEUI_LIB}
    ${GLIB2_LIBRARIES}
    Threads::Threads
    m
)

# Models panel manual test app
add_executable(test_models_panel_app
    test_models_panel_app.cpp
    ../src/kiko_models_panel.cpp
    ../src/kiko_model_dialog.cpp
    ${CMAKE_CURRENT_BINARY_DIR}/moc_kiko_models_panel.cpp
    ${CMAKE_CURRENT_BINARY_DIR}/moc_kiko_model_dialog.cpp
)

target_include_directories(test_models_panel_app PRIVATE
    ${TQT_COMPAT_INCLUDE_DIRS}
    ${TQT_INCLUDE_DIRS}
    ${TDE_INCLUDE_DIRS}
    ${GLIB2_INCLUDE_DIRS}
    ${CMAKE_CURRENT_SOURCE_DIR}
    ${CMAKE_CURRENT_SOURCE_DIR}/../src
    ${KT_COMMON}
    ${KT_CJSON}
)

target_link_libraries(test_models_panel_app
    kt_core_test
    ${TQT_LIBRARY}
    ${TDE_TDECORE_LIB}
    ${TDE_TDEUI_LIB}
    ${GLIB2_LIBRARIES}
    Threads::Threads
    m
)

# Panels manual test app (tabbed)
if(TQT_MOC)
    add_custom_command(
        OUTPUT ${CMAKE_CURRENT_BINARY_DIR}/test_panels_app.moc
        COMMAND ${TQT_MOC} ${CMAKE_CURRENT_SOURCE_DIR}/test_panels_app.cpp -o ${CMAKE_CURRENT_BINARY_DIR}/test_panels_app.moc
        DEPENDS ${CMAKE_CURRENT_SOURCE_DIR}/test_panels_app.cpp
        COMMENT "Running TQt3 moc on test_panels_app.cpp"
    )
    add_custom_command(
        OUTPUT ${CMAKE_CURRENT_BINARY_DIR}/moc_kiko_log_panel.cpp
        COMMAND ${TQT_MOC} ${CMAKE_CURRENT_SOURCE_DIR}/../src/kiko_log_panel.h -o ${CMAKE_CURRENT_BINARY_DIR}/moc_kiko_log_panel.cpp
        DEPENDS ${CMAKE_CURRENT_SOURCE_DIR}/../src/kiko_log_panel.h
        COMMENT "Running TQt3 moc on kiko_log_panel.h (tests)"
    )
    add_custom_command(
        OUTPUT ${CMAKE_CURRENT_BINARY_DIR}/moc_kiko_model_dialog.cpp
        COMMAND ${TQT_MOC} ${CMAKE_CURRENT_SOURCE_DIR}/../src/kiko_model_dialog.h -o ${CMAKE_CURRENT_BINARY_DIR}/moc_kiko_model_dialog.cpp
        DEPENDS ${CMAKE_CURRENT_SOURCE_DIR}/../src/kiko_model_dialog.h
        COMMENT "Running TQt3 moc on kiko_model_dialog.h (tests)"
    )
endif()

add_executable(test_panels_app
    test_panels_app.cpp
    ../src/kiko_models_panel.cpp
    ../src/kiko_model_dialog.cpp
    ../src/kiko_log_panel.cpp
    ${CMAKE_CURRENT_BINARY_DIR}/moc_kiko_models_panel.cpp
    ${CMAKE_CURRENT_BINARY_DIR}/moc_kiko_model_dialog.cpp
    ${CMAKE_CURRENT_BINARY_DIR}/moc_kiko_log_panel.cpp
)
set_source_files_properties(test_panels_app.cpp PROPERTIES OBJECT_DEPENDS ${CMAKE_CURRENT_BINARY_DIR}/test_panels_app.moc)

target_include_directories(test_panels_app PRIVATE
    ${TQT_COMPAT_INCLUDE_DIRS}
    ${TQT_INCLUDE_DIRS}
    ${TDE_INCLUDE_DIRS}
    ${GLIB2_INCLUDE_DIRS}
    ${CMAKE_CURRENT_SOURCE_DIR}
    ${CMAKE_CURRENT_SOURCE_DIR}/../src
    ${CMAKE_CURRENT_BINARY_DIR}
    ${KT_COMMON}
    ${KT_CJSON}
)

target_link_libraries(test_panels_app
    kt_core_test
    ${TQT_LIBRARY}
    ${TDE_TDECORE_LIB}
    ${TDE_TDEUI_LIB}
    ${GLIB2_LIBRARIES}
    ${SQLITE3_LIB}
    Threads::Threads
    m
)

# Test target
add_custom_target(check
    COMMAND ./run_tests
    DEPENDS run_tests
    WORKING_DIRECTORY ${CMAKE_CURRENT_BINARY_DIR}
    COMMENT "Running kiko-tqt3 tests"
)