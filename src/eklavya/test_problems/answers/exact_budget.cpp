#include <bits/stdc++.h>
using namespace std;

long long solution(vector<int>& moves, int goal) {
    unordered_map<long long, int> seen;
    seen[0] = 1;
    long long total = 0;
    long long found = 0;
    for (int move : moves) {
        total += move;
        auto earlier = seen.find(total - goal);
        if (earlier != seen.end()) found += earlier->second;
        seen[total]++;
    }
    return found;
}
