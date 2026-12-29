#include <bits/stdc++.h>
using namespace std;

vector<int> solution(vector<int>& needs, int tills) {
    // {time when the till is free, till number}
    priority_queue<pair<int, int>, vector<pair<int, int>>, greater<>> free_tills;
    for (int i = 0; i < tills; i++) free_tills.push({0, i});

    vector<int> work(tills, 0);
    for (int minutes : needs) {
        auto [free_at, till] = free_tills.top();
        free_tills.pop();
        work[till] += minutes;
        free_tills.push({free_at + minutes, till});
    }
    return work;
}
