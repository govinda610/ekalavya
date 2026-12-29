#include <bits/stdc++.h>
using namespace std;

string solution(string& row, vector<int>& groups) {
    string seats = row;
    for (int group : groups) {
        size_t at = seats.find(string(group, '.'));
        if (at != string::npos) seats.replace(at, group, group, '#');
    }
    return seats;
}
