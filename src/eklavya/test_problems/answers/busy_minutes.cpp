#include <bits/stdc++.h>
using namespace std;

int solution(vector<vector<int>>& meetings) {
    vector<vector<int>> by_start = meetings;
    sort(by_start.begin(), by_start.end());
    int total = 0;
    int covered = 0;
    for (const vector<int>& meeting : by_start) {
        int start = meeting[0], end = meeting[1];
        total += max(0, end - max(start, covered));
        covered = max(covered, end);
    }
    return total;
}
