#include <bits/stdc++.h>
using namespace std;

int solution(vector<string>& plan) {
    int rows = plan.size(), cols = plan[0].size();
    vector<vector<int>> distance(rows, vector<int>(cols, -1));
    queue<pair<int, int>> frontier;
    for (int r = 0; r < rows; r++) {
        for (int c = 0; c < cols; c++) {
            if (plan[r][c] == 'E') {
                distance[r][c] = 0;
                frontier.push({r, c});
            }
        }
    }

    const int moves[4][2] = {{1, 0}, {-1, 0}, {0, 1}, {0, -1}};
    int worst = 0;
    while (!frontier.empty()) {
        auto [r, c] = frontier.front();
        frontier.pop();
        for (auto [dr, dc] : moves) {
            int nr = r + dr, nc = c + dc;
            if (nr < 0 || nr >= rows || nc < 0 || nc >= cols) continue;
            if (plan[nr][nc] == '#' || distance[nr][nc] != -1) continue;
            distance[nr][nc] = distance[r][c] + 1;
            worst = distance[nr][nc];
            frontier.push({nr, nc});
        }
    }

    for (int r = 0; r < rows; r++) {
        for (int c = 0; c < cols; c++) {
            if (plan[r][c] == '.' && distance[r][c] == -1) return -1;
        }
    }
    return worst;
}
