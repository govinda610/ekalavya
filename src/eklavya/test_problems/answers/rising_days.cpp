#include <bits/stdc++.h>
using namespace std;

int solution(vector<int>& orders) {
    int best = 0;
    int run = 0;
    for (size_t i = 0; i < orders.size(); i++) {
        run = (i > 0 && orders[i] > orders[i - 1]) ? run + 1 : 1;
        best = max(best, run);
    }
    return best;
}
