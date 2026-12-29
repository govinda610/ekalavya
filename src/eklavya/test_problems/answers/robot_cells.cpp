#include <bits/stdc++.h>
using namespace std;

int solution(int rows, int cols, string& commands) {
    const int moves[4][2] = {{0, 1}, {1, 0}, {0, -1}, {-1, 0}};
    int direction = 0;
    int r = 0, c = 0;
    set<pair<int, int>> cleaned = {{0, 0}};
    for (char command : commands) {
        if (command == 'F') {
            int nr = r + moves[direction][0];
            int nc = c + moves[direction][1];
            if (nr >= 0 && nr < rows && nc >= 0 && nc < cols) {
                r = nr;
                c = nc;
                cleaned.insert({r, c});
            }
        } else {
            direction = (direction + (command == 'R' ? 1 : 3)) % 4;
        }
    }
    return cleaned.size();
}
