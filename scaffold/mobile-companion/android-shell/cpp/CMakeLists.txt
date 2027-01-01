cmake_minimum_required(VERSION 3.22.1)
project("trollie_llama_jni" LANGUAGES C CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

option(TROLLIE_USE_LLAMA_CPP "Link native llama.cpp submodule with Vulkan GPU support" OFF)

add_library(trollie_llama_jni SHARED llama_slot_jni.cpp)

if(TROLLIE_USE_LLAMA_CPP AND EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/third_party/llama.cpp/CMakeLists.txt")
    set(GGML_VULKAN ON CACHE BOOL "Enable Vulkan backend on Android" FORCE)
    set(LLAMA_BUILD_TESTS OFF CACHE BOOL "" FORCE)
    set(LLAMA_BUILD_EXAMPLES OFF CACHE BOOL "" FORCE)
    add_subdirectory(third_party/llama.cpp)
    target_compile_definitions(trollie_llama_jni PRIVATE TROLLIE_HAS_LLAMA_CPP=1)
    target_link_libraries(trollie_llama_jni PRIVATE llama log android)
else()
    target_link_libraries(trollie_llama_jni PRIVATE log android)
endif()
