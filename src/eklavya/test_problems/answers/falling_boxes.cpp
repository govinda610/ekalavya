#include <bits/stdc++.h>
using namespace std;

vector<string> solution(vector<string>& room) {
    int rows = room.size(), cols = room[0].size();
    vector<string> result(rows, string(cols, '.'));
    for (int c = 0; c < cols; c++) {
        int lowest_free = rows - 1;
        for (int r = rows - 1; r >= 0; r--) {
            if (room[r][c] == '#') {
                result[r][c] = '#';
                lowest_free = r - 1;
            } else if (room[r][c] == 'o') {
                result[lowest_free][c] = 'o';
                lowest_free--;
            }
        }
    }
    return result;
}
