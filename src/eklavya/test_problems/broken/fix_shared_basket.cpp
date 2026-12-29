#include <bits/stdc++.h>
using namespace std;

vector<vector<int>> solution(int rows, int cols, vector<vector<int>>& bookings) {
    vector<int> seats(rows * cols);   // all seats in one list, row after row
    for (auto& b : bookings) {
        int at = b[0] * rows + b[1];
        if (at >= 0 && at < rows * cols) {
            seats[at]++;
        }
    }
    vector<vector<int>> plan;
    for (int r = 0; r < rows; r++) {
        plan.push_back(vector<int>(seats.begin() + r * cols, seats.begin() + (r + 1) * cols));
    }
    return plan;
}
