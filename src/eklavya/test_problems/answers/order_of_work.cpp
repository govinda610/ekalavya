#include <bits/stdc++.h>
using namespace std;

vector<int> solution(int n, vector<vector<int>>& rules) {
    vector<vector<int>> after(n);
    vector<int> waiting_for(n, 0);
    for (const vector<int>& rule : rules) {
        after[rule[0]].push_back(rule[1]);
        waiting_for[rule[1]]++;
    }

    priority_queue<int, vector<int>, greater<int>> ready;
    for (int job = 0; job < n; job++) {
        if (waiting_for[job] == 0) ready.push(job);
    }

    vector<int> order;
    while (!ready.empty()) {
        int job = ready.top();
        ready.pop();
        order.push_back(job);
        for (int next : after[job]) {
            if (--waiting_for[next] == 0) ready.push(next);
        }
    }
    if ((int)order.size() < n) return {};
    return order;
}
