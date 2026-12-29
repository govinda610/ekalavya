#include <bits/stdc++.h>
using namespace std;

int solution(long long n) {
    int steps = 0;
    while (n > 9) {
        long long product = 1;
        for (long long rest = n; rest > 0; rest /= 10) {
            if (rest % 10 != 0) product *= rest % 10;
        }
        n = product;
        steps++;
    }
    return steps;
}
