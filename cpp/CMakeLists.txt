cmake_minimum_required(VERSION 3.20)
project(htf_grid VERSION 1.0.0 LANGUAGES CXX)

option(HTF_BUILD_TESTS "Build the C++ unit test binary" ON)
option(HTF_USE_OPENMP "Parallelise the grid search with OpenMP when available" ON)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

if(NOT CMAKE_BUILD_TYPE AND NOT CMAKE_CONFIGURATION_TYPES)
    set(CMAKE_BUILD_TYPE Release CACHE STRING "Build type" FORCE)
endif()

add_library(htf_core STATIC
    src/indicators.cpp
    src/backtest.cpp
    src/engine.cpp
)
target_include_directories(htf_core PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/include)
target_compile_features(htf_core PUBLIC cxx_std_17)

if(MSVC)
    target_compile_options(htf_core PRIVATE /W3 /permissive-)
else()
    target_compile_options(htf_core PRIVATE -Wall -Wextra)
endif()

if(HTF_USE_OPENMP)
    find_package(OpenMP)
    if(OpenMP_CXX_FOUND)
        target_link_libraries(htf_core PUBLIC OpenMP::OpenMP_CXX)
    endif()
endif()

add_executable(htf_grid src/main.cpp)
target_link_libraries(htf_grid PRIVATE htf_core)

install(TARGETS htf_grid RUNTIME DESTINATION bin)

if(HTF_BUILD_TESTS)
    enable_testing()
    add_executable(htf_cpp_tests tests/test_indicators.cpp)
    target_link_libraries(htf_cpp_tests PRIVATE htf_core)
    add_test(NAME htf_cpp_tests COMMAND htf_cpp_tests)
endif()
