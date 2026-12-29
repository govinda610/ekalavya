#include <bits/stdc++.h>
using namespace std;

vector<int> solution(int n, vector<vector<int>>& changes) {
    vector<long long> difference(n + 1, 0);
    for (const vector<int>& change : changes) {
        difference[change[0]] += change[2];
        difference[change[1] + 1] -= change[2];
    }
    vector<int> prices(n);
    long long price = 0;
    for (int i = 0; i < n; i++) {
        price += difference[i];
        prices[i] = price;
    }
    return prices;
}
