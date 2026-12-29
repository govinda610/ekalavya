#include <bits/stdc++.h>
using namespace std;

long long solution(int n, vector<vector<int>>& roads) {
    vector<vector<pair<int, int>>> neighbours(n);
    for (const vector<int>& road : roads) {
        neighbours[road[0]].push_back({road[1], road[2]});
        neighbours[road[1]].push_back({road[0], road[2]});
    }

    // State: (town, voucher already used).
    vector<array<long long, 2>> best(n, {LLONG_MAX, LLONG_MAX});
    priority_queue<tuple<long long, int, int>, vector<tuple<long long, int, int>>, greater<>> pending;
    auto relax = [&](long long cost, int town, int used) {
        if (cost < best[town][used]) {
            best[town][used] = cost;
            pending.push({cost, town, used});
        }
    };
    relax(0, 0, 0);
    while (!pending.empty()) {
        auto [cost, town, used] = pending.top();
        pending.pop();
        if (cost > best[town][used]) continue;
        if (town == n - 1) return cost;
        for (auto [next, price] : neighbours[town]) {
            relax(cost + price, next, used);
            if (!used) relax(cost + price / 2, next, 1);
        }
    }
    return -1;
}
