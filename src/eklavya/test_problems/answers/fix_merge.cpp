#include <bits/stdc++.h>
using namespace std;

vector<int> solution(vector<int>& a, vector<int>& b) {
    vector<int> merged;
    size_t i = 0, j = 0;
    while (i < a.size() || j < b.size()) {
        int next;
        if (j == b.size() || (i < a.size() && a[i] <= b[j])) {
            next = a[i++];
        } else {
            next = b[j++];
        }
        if (merged.empty() || merged.back() != next) merged.push_back(next);
    }
    return merged;
}
