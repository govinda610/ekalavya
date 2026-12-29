#include <bits/stdc++.h>
using namespace std;

int solution(vector<int>& values, int price) {
    vector<int> best(price + 1, price + 1);
    best[0] = 0;
    for (int v : values) {
        for (int p = v; p <= price; p++) {
            best[p] = min(best[p], best[p - v] + 1);
        }
    }
    return best[price] > price ? -1 : best[price];
}
