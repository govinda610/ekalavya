#include <bits/stdc++.h>
using namespace std;

vector<int> solution(vector<string>& plan) {
    int rows = plan.size(), cols = plan[0].size();
    vector<vector<bool>> seen(rows, vector<bool>(cols, false));
    const int moves[4][2] = {{1, 0}, {-1, 0}, {0, 1}, {0, -1}};
    vector<int> sizes;
    for (int r = 0; r < rows; r++) {
        for (int c = 0; c < cols; c++) {
            if (plan[r][c] == '#' || seen[r][c]) continue;
            seen[r][c] = true;
            stack<pair<int, int>> pending;
            pending.push({r, c});
            int size = 0;
            while (!pending.empty()) {
                auto [y, x] = pending.top();
                pending.pop();
                size++;
                for (auto [dy, dx] : moves) {
                    int ny = y + dy, nx = x + dx;
                    if (ny < 0 || ny >= rows || nx < 0 || nx >= cols) continue;
                    if (plan[ny][nx] != '.' || seen[ny][nx]) continue;
                    seen[ny][nx] = true;
                    pending.push({ny, nx});
                }
            }
            sizes.push_back(size);
        }
    }
    sort(sizes.rbegin(), sizes.rend());
    return sizes;
}
