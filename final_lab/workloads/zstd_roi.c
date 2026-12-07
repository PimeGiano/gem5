#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include <gem5/m5ops.h>
#include <zstd.h>

int
main(int argc, char **argv)
{
    if (argc != 2)
        return 2;
    FILE *file = fopen(argv[1], "rb");
    if (!file || fseek(file, 0, SEEK_END) != 0)
        return 2;
    long length = ftell(file);
    if (length <= 0 || fseek(file, 0, SEEK_SET) != 0)
        return 2;

    size_t size = (size_t)length;
    size_t capacity = ZSTD_compressBound(size);
    char *input = malloc(size);
    char *output = malloc(capacity);
    char *decoded = malloc(size);
    ZSTD_CCtx *context = ZSTD_createCCtx();
    if (!input || !output || !decoded || !context ||
        fread(input, 1, size, file) != size)
        return 2;
    fclose(file);

    m5_work_begin(0, 0);
    size_t compressed = ZSTD_compressCCtx(context, output, capacity,
                                          input, size, 3);
    m5_work_end(0, 0);

    int passed = !ZSTD_isError(compressed);
    if (passed) {
        size_t unpacked = ZSTD_decompress(decoded, size, output, compressed);
        passed = unpacked == size && memcmp(input, decoded, size) == 0;
    }
    printf("Zstandard %s | input=%zu | compressed=%zu\n",
           ZSTD_versionString(), size, compressed);
    printf("Verification: %s\n", passed ? "PASS" : "FAIL");
    ZSTD_freeCCtx(context);
    free(decoded);
    free(output);
    free(input);
    return passed ? 0 : 1;
}
