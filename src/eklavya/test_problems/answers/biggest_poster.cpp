#include <bits/stdc++.h>
using namespace std;

long long solution(vector<int>& heights) {
    int n = heights.size();
    stack<pair<int, int>> rising;  // {leftmost start, height}
    long long best = 0;
    for (int i = 0; i <= n; i++) {
        int height = i < n ? heights[i] : -1;
        int start = i;
        while (!rising.empty() && rising.top().second >= height) {
            auto [left, tall] = rising.top();
            rising.pop();
            best = max(best, static_cast<long long>(tall) * (i - left));
            start = left;
        }
        rising.push({start, height});
    }
    return best;
}
