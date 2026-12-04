add_executable(kiko_tests test_main.c)
target_link_libraries(kiko_tests PRIVATE kiko)
target_compile_options(kiko_tests PRIVATE -Wall -Wextra -Wpedantic)
add_test(NAME kiko_tests COMMAND kiko_tests)
