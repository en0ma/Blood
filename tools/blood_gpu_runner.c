/*
 * Blood native GPU compute runner (OpenCL C via dlopen, zero build-time ICD deps).
 * Build on Linux with: cc -O2 tools/blood_gpu_runner.c -ldl -o blood-gpu-runner
 *
 * Modes:
 *   --probe [--ssbo-bytes N ...]
 *       Probes live OpenCL platforms/GPUs via libOpenCL.so.1. Prints
 *       BLOOD_GPU_DEVICE_READY vendor=<name> and exits 0 iff an OpenCL GPU
 *       device is actually present; otherwise exits 2 honestly.
 *   --render --ssbo <bgpu.bin> --kernel <kernel.cl> --req <bgrq.bin> --out <bgrp.bin>
 *       Executes blood_trace_bvh on the active OpenCL GPU device and writes
 *       "BGRP" + uint32 width + uint32 height + float32[4*w*h] linear RGBA.
 */
#include <dlfcn.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef int32_t cl_int;
typedef uint32_t cl_uint;
typedef uint64_t cl_ulong;
typedef void* cl_platform_id;
typedef void* cl_device_id;
typedef void* cl_context;
typedef void* cl_command_queue;
typedef void* cl_mem;
typedef void* cl_program;
typedef void* cl_kernel;

#define CL_SUCCESS 0
#define CL_DEVICE_TYPE_GPU (1u << 2)
#define CL_DEVICE_VENDOR 0x102C
#define CL_MEM_READ_ONLY (1u << 2)
#define CL_MEM_WRITE_ONLY (1u << 1)
#define CL_MEM_COPY_HOST_PTR (1u << 5)
#define CL_TRUE 1

typedef cl_int (*pfn_clGetPlatformIDs)(cl_uint, cl_platform_id*, cl_uint*);
typedef cl_int (*pfn_clGetDeviceIDs)(cl_platform_id, cl_ulong, cl_uint, cl_device_id*, cl_uint*);
typedef cl_int (*pfn_clGetDeviceInfo)(cl_device_id, cl_uint, size_t, void*, size_t*);
typedef cl_context (*pfn_clCreateContext)(const intptr_t*, cl_uint, const cl_device_id*, void*, void*, cl_int*);
typedef cl_command_queue (*pfn_clCreateCommandQueue)(cl_context, cl_device_id, cl_ulong, cl_int*);
typedef cl_mem (*pfn_clCreateBuffer)(cl_context, cl_ulong, size_t, void*, cl_int*);
typedef cl_program (*pfn_clCreateProgramWithSource)(cl_context, cl_uint, const char**, const size_t*, cl_int*);
typedef cl_int (*pfn_clBuildProgram)(cl_program, cl_uint, const cl_device_id*, const char*, void*, void*);
typedef cl_kernel (*pfn_clCreateKernel)(cl_program, const char*, cl_int*);
typedef cl_int (*pfn_clSetKernelArg)(cl_kernel, cl_uint, size_t, const void*);
typedef cl_int (*pfn_clEnqueueNDRangeKernel)(cl_command_queue, cl_kernel, cl_uint, const size_t*, const size_t*, const size_t*, cl_uint, const void*, void*);
typedef cl_int (*pfn_clEnqueueReadBuffer)(cl_command_queue, cl_mem, cl_uint, size_t, size_t, void*, cl_uint, const void*, void*);
typedef cl_int (*pfn_clFinish)(cl_command_queue);
typedef cl_int (*pfn_clReleaseMemObject)(cl_mem);
typedef cl_int (*pfn_clReleaseKernel)(cl_kernel);
typedef cl_int (*pfn_clReleaseProgram)(cl_program);
typedef cl_int (*pfn_clReleaseCommandQueue)(cl_command_queue);
typedef cl_int (*pfn_clReleaseContext)(cl_context);

static uint32_t rd_u32(const uint8_t* p) {
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}
static float rd_f32(const uint8_t* p) {
    uint32_t u = rd_u32(p);
    float f = 0.0f;
    memcpy(&f, &u, sizeof(f));
    return f;
}
static uint8_t* read_file_all(const char* path, size_t* out_len) {
    FILE* f = fopen(path, "rb");
    if (!f) return NULL;
    if (fseek(f, 0, SEEK_END) != 0) { fclose(f); return NULL; }
    long sz = ftell(f);
    if (sz <= 0 || fseek(f, 0, SEEK_SET) != 0) { fclose(f); return NULL; }
    uint8_t* buf = (uint8_t*)malloc((size_t)sz + 1);
    if (!buf) { fclose(f); return NULL; }
    size_t got = fread(buf, 1, (size_t)sz, f);
    fclose(f);
    if (got != (size_t)sz) { free(buf); return NULL; }
    buf[sz] = 0;
    *out_len = (size_t)sz;
    return buf;
}

int main(int argc, char** argv) {
    int mode_probe = 0, mode_render = 0;
    const char *ssbo_path = NULL, *kernel_path = NULL, *req_path = NULL, *out_path = NULL;
    for (int i = 1; i < argc; ++i) {
        if (strcmp(argv[i], "--probe") == 0) mode_probe = 1;
        else if (strcmp(argv[i], "--render") == 0) mode_render = 1;
        else if (strcmp(argv[i], "--ssbo") == 0 && i + 1 < argc) ssbo_path = argv[++i];
        else if (strcmp(argv[i], "--kernel") == 0 && i + 1 < argc) kernel_path = argv[++i];
        else if (strcmp(argv[i], "--req") == 0 && i + 1 < argc) req_path = argv[++i];
        else if (strcmp(argv[i], "--out") == 0 && i + 1 < argc) out_path = argv[++i];
    }

    void* lib = dlopen("libOpenCL.so.1", RTLD_NOW);
    if (!lib) lib = dlopen("libOpenCL.so", RTLD_NOW);
    if (!lib) {
        fprintf(stderr, "no libOpenCL.so available\n");
        return 2;
    }

    pfn_clGetPlatformIDs pGetPlatforms = (pfn_clGetPlatformIDs)dlsym(lib, "clGetPlatformIDs");
    pfn_clGetDeviceIDs pGetDevices = (pfn_clGetDeviceIDs)dlsym(lib, "clGetDeviceIDs");
    pfn_clGetDeviceInfo pGetDevInfo = (pfn_clGetDeviceInfo)dlsym(lib, "clGetDeviceInfo");
    if (!pGetPlatforms || !pGetDevices || !pGetDevInfo) { dlclose(lib); return 2; }

    cl_platform_id plats[16];
    cl_uint n_plats = 0;
    if (pGetPlatforms(16, plats, &n_plats) != CL_SUCCESS || n_plats == 0) {
        fprintf(stderr, "no OpenCL platforms found\n");
        dlclose(lib);
        return 2;
    }

    cl_device_id gpu = NULL;
    char vendor[128] = "unknown";
    for (cl_uint p = 0; p < n_plats && !gpu; ++p) {
        cl_device_id devs[8];
        cl_uint n_devs = 0;
        if (pGetDevices(plats[p], CL_DEVICE_TYPE_GPU, 8, devs, &n_devs) == CL_SUCCESS && n_devs > 0) {
            gpu = devs[0];
            size_t vsz = 0;
            if (pGetDevInfo(gpu, CL_DEVICE_VENDOR, sizeof(vendor) - 1, vendor, &vsz) == CL_SUCCESS) {
                vendor[sizeof(vendor) - 1] = 0;
            }
        }
    }
    if (!gpu) {
        fprintf(stderr, "no OpenCL GPU device found\n");
        dlclose(lib);
        return 2;
    }

    printf("BLOOD_GPU_DEVICE_READY vendor=%s\n", vendor);
    if (mode_probe && !mode_render) {
        dlclose(lib);
        return 0;
    }
    if (!mode_render || !ssbo_path || !kernel_path || !req_path || !out_path) {
        fprintf(stderr, "missing --render inputs\n");
        dlclose(lib);
        return 1;
    }

    pfn_clCreateContext pCtx = (pfn_clCreateContext)dlsym(lib, "clCreateContext");
    pfn_clCreateCommandQueue pQueue = (pfn_clCreateCommandQueue)dlsym(lib, "clCreateCommandQueue");
    pfn_clCreateBuffer pBuf = (pfn_clCreateBuffer)dlsym(lib, "clCreateBuffer");
    pfn_clCreateProgramWithSource pProg = (pfn_clCreateProgramWithSource)dlsym(lib, "clCreateProgramWithSource");
    pfn_clBuildProgram pBuild = (pfn_clBuildProgram)dlsym(lib, "clBuildProgram");
    pfn_clCreateKernel pKern = (pfn_clCreateKernel)dlsym(lib, "clCreateKernel");
    pfn_clSetKernelArg pArg = (pfn_clSetKernelArg)dlsym(lib, "clSetKernelArg");
    pfn_clEnqueueNDRangeKernel pRun = (pfn_clEnqueueNDRangeKernel)dlsym(lib, "clEnqueueNDRangeKernel");
    pfn_clEnqueueReadBuffer pRead = (pfn_clEnqueueReadBuffer)dlsym(lib, "clEnqueueReadBuffer");
    pfn_clFinish pFinish = (pfn_clFinish)dlsym(lib, "clFinish");
    pfn_clReleaseMemObject pRelMem = (pfn_clReleaseMemObject)dlsym(lib, "clReleaseMemObject");
    pfn_clReleaseKernel pRelKern = (pfn_clReleaseKernel)dlsym(lib, "clReleaseKernel");
    pfn_clReleaseProgram pRelProg = (pfn_clReleaseProgram)dlsym(lib, "clReleaseProgram");
    pfn_clReleaseCommandQueue pRelQ = (pfn_clReleaseCommandQueue)dlsym(lib, "clReleaseCommandQueue");
    pfn_clReleaseContext pRelCtx = (pfn_clReleaseContext)dlsym(lib, "clReleaseContext");
    if (!pCtx || !pQueue || !pBuf || !pProg || !pBuild || !pKern || !pArg || !pRun || !pRead || !pFinish) {
        dlclose(lib);
        return 2;
    }

    size_t ssbo_len = 0, cl_len = 0, req_len = 0;
    uint8_t* ssbo = read_file_all(ssbo_path, &ssbo_len);
    uint8_t* cl_src = read_file_all(kernel_path, &cl_len);
    uint8_t* req = read_file_all(req_path, &req_len);
    if (!ssbo || !cl_src || !req || ssbo_len < 16 || req_len < 64 ||
        rd_u32(ssbo) != 0x42475055u ||
        (memcmp(req, "BGRQ", 4) != 0 && memcmp(req, "BGR2", 4) != 0)) {
        free(ssbo); free(cl_src); free(req); dlclose(lib);
        return 1;
    }

    uint32_t n_nodes = rd_u32(ssbo + 4);
    uint32_t n_tris = rd_u32(ssbo + 8);
    uint32_t n_mats = rd_u32(ssbo + 12);
    size_t nodes_off = 16;
    size_t tris_off = nodes_off + (size_t)n_nodes * 40u;
    size_t mats_off = tris_off + (size_t)n_tris * 60u;
    if (mats_off + (size_t)n_mats * 40u > ssbo_len) {
        free(ssbo); free(cl_src); free(req); dlclose(lib);
        return 1;
    }

    uint32_t width = rd_u32(req + 4);
    uint32_t height = rd_u32(req + 8);
    float cam_eye[4] = { rd_f32(req + 12), rd_f32(req + 16), rd_f32(req + 20), 0.0f };
    float cam_fwd[4] = { rd_f32(req + 24), rd_f32(req + 28), rd_f32(req + 32), 0.0f };
    float cam_right[4] = { rd_f32(req + 36), rd_f32(req + 40), rd_f32(req + 44), 0.0f };
    float cam_up[4] = { rd_f32(req + 48), rd_f32(req + 52), rd_f32(req + 56), 0.0f };
    float inv_fx = rd_f32(req + 60);

    int is_v2 = (memcmp(req, "BGR2", 4) == 0 && req_len >= 88);
    uint32_t samples = is_v2 ? rd_u32(req + 64) : 1u;
    if (samples == 0u) samples = 1u;
    uint32_t env_enabled = is_v2 ? rd_u32(req + 68) : 0u;
    float bg_col[4] = {
        is_v2 ? rd_f32(req + 72) : 0.05f,
        is_v2 ? rd_f32(req + 76) : 0.06f,
        is_v2 ? rd_f32(req + 80) : 0.08f,
        1.0f
    };
    uint32_t n_lights = is_v2 ? rd_u32(req + 84) : 0u;
    if (is_v2 && 88u + (size_t)n_lights * 64u > req_len) {
        free(ssbo); free(cl_src); free(req); dlclose(lib);
        return 1;
    }
    const uint8_t* lights_ptr = (is_v2 && n_lights > 0u) ? (req + 88) : NULL;
    uint8_t dummy_light[64];
    memset(dummy_light, 0, sizeof(dummy_light));
    size_t light_bytes = (n_lights > 0u) ? ((size_t)n_lights * 64u) : sizeof(dummy_light);

    cl_int err = 0;
    cl_context ctx = pCtx(NULL, 1, &gpu, NULL, NULL, &err);
    cl_command_queue q = pQueue(ctx, gpu, 0, &err);
    cl_mem b_nodes = pBuf(ctx, CL_MEM_READ_ONLY | CL_MEM_COPY_HOST_PTR, n_nodes ? (size_t)n_nodes * 40u : 40u, ssbo + nodes_off, &err);
    cl_mem b_tris = pBuf(ctx, CL_MEM_READ_ONLY | CL_MEM_COPY_HOST_PTR, n_tris ? (size_t)n_tris * 60u : 60u, ssbo + tris_off, &err);
    cl_mem b_mats = pBuf(ctx, CL_MEM_READ_ONLY | CL_MEM_COPY_HOST_PTR, n_mats ? (size_t)n_mats * 40u : 40u, ssbo + mats_off, &err);
    cl_mem b_lights = pBuf(ctx, CL_MEM_READ_ONLY | CL_MEM_COPY_HOST_PTR, light_bytes, lights_ptr ? (void*)lights_ptr : (void*)dummy_light, &err);
    size_t fb_bytes = (size_t)width * (size_t)height * 16u;
    cl_mem b_out = pBuf(ctx, CL_MEM_WRITE_ONLY, fb_bytes, NULL, &err);

    const char* src_ptr = (const char*)cl_src;
    cl_program prog = pProg(ctx, 1, &src_ptr, &cl_len, &err);
    err = pBuild(prog, 1, &gpu, "", NULL, NULL);
    cl_kernel kern = pKern(prog, is_v2 ? "blood_trace_bvh_lit" : "blood_trace_bvh", &err);
    pArg(kern, 0, sizeof(cl_mem), &b_nodes);
    pArg(kern, 1, sizeof(cl_uint), &n_nodes);
    pArg(kern, 2, sizeof(cl_mem), &b_tris);
    pArg(kern, 3, sizeof(cl_mem), &b_mats);
    if (is_v2) {
        pArg(kern, 4, sizeof(cl_mem), &b_lights);
        pArg(kern, 5, sizeof(cl_uint), &n_lights);
        pArg(kern, 6, sizeof(cl_mem), &b_out);
        pArg(kern, 7, sizeof(cl_uint), &width);
        pArg(kern, 8, sizeof(cl_uint), &height);
        pArg(kern, 9, 16, cam_eye);
        pArg(kern, 10, 16, cam_fwd);
        pArg(kern, 11, 16, cam_right);
        pArg(kern, 12, 16, cam_up);
        pArg(kern, 13, sizeof(float), &inv_fx);
        pArg(kern, 14, sizeof(cl_uint), &samples);
        pArg(kern, 15, sizeof(cl_uint), &env_enabled);
        pArg(kern, 16, 16, bg_col);
    } else {
        pArg(kern, 4, sizeof(cl_mem), &b_out);
        pArg(kern, 5, sizeof(cl_uint), &width);
        pArg(kern, 6, sizeof(cl_uint), &height);
        pArg(kern, 7, 16, cam_eye);
        pArg(kern, 8, 16, cam_fwd);
        pArg(kern, 9, 16, cam_right);
        pArg(kern, 10, 16, cam_up);
        pArg(kern, 11, sizeof(float), &inv_fx);
    }

    size_t gsz[2] = { (size_t)width, (size_t)height };
    pRun(q, kern, 2, NULL, gsz, NULL, 0, NULL, NULL);
    pFinish(q);

    float* host_fb = (float*)malloc(fb_bytes);
    pRead(q, b_out, CL_TRUE, 0, fb_bytes, host_fb, 0, NULL, NULL);

    FILE* out = fopen(out_path, "wb");
    if (out) {
        fwrite("BGRP", 1, 4, out);
        fwrite(&width, 4, 1, out);
        fwrite(&height, 4, 1, out);
        fwrite(host_fb, 1, fb_bytes, out);
        fclose(out);
    }

    free(host_fb);
    if (pRelMem) { pRelMem(b_nodes); pRelMem(b_tris); pRelMem(b_mats); pRelMem(b_lights); pRelMem(b_out); }
    if (pRelKern) pRelKern(kern);
    if (pRelProg) pRelProg(prog);
    if (pRelQ) pRelQ(q);
    if (pRelCtx) pRelCtx(ctx);
    free(ssbo); free(cl_src); free(req);
    dlclose(lib);
    return out ? 0 : 1;
}
