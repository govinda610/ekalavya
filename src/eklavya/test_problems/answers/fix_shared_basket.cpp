#include <bits/stdc++.h>
using namespace std;

vector<vector<int>> solution(int rows, int cols, vector<vector<int>>& bookings) {
    vector<vector<int>> plan(rows, vector<int>(cols, 0));
    for (const vector<int>& booking : bookings) {
        int r = booking[0], c = booking[1];
        if (r >= 0 && r < rows && c >= 0 && c < cols) plan[r][c]++;
    }
    return plan;
}
