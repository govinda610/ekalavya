#include <bits/stdc++.h>
using namespace std;

vector<int> solution(vector<vector<int>>& shifts, int need) {
    vector<int> short_overlaps;
    for (int i = 0; i + 1 < (int)shifts.size(); i++) {
        int shared = min(shifts[i][1], shifts[i + 1][1]) - max(shifts[i][0], shifts[i + 1][0]);
        if (shared < need) short_overlaps.push_back(i);
    }
    return short_overlaps;
}
