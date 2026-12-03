#include <cstdio>
#include <cstdlib>
#include <vector>

int main(int argc, char *argv[]) {
    int N = (argc > 1) ? std::atoi(argv[1]) : 10000;
    std::vector<char> composite(N + 1, 0);
    int count = 0;
    for (int i = 2; i <= N; ++i) {
        if (!composite[i]) {
            ++count;
            for (long long j = (long long)i * i; j <= N; j += i)
                composite[j] = 1;
        }
    }
    printf("primes below %d: %d\n", N, count);
    return 0;
}