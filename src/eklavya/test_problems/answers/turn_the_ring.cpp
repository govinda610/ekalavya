#include <bits/stdc++.h>
using namespace std;

vector<vector<int>> solution(vector<vector<int>>& grid, int k) {
    int rows = grid.size(), cols = grid[0].size();
    vector<pair<int, int>> ring;  // clockwise from the top left corner
    for (int c = 0; c < cols; c++) ring.push_back({0, c});
    for (int r = 1; r < rows; r++) ring.push_back({r, cols - 1});
    for (int c = cols - 2; c >= 0; c--) ring.push_back({rows - 1, c});
    for (int r = rows - 2; r > 0; r--) ring.push_back({r, 0});

    int length = ring.size();
    int shift = k % length;
    vector<vector<int>> turned = grid;
    for (int i = 0; i < length; i++) {
        auto [from_r, from_c] = ring[i];
        auto [to_r, to_c] = ring[(i + shift) % length];
        turned[to_r][to_c] = grid[from_r][from_c];
    }
    return turned;
}
