#include <bits/stdc++.h>
using namespace std;

long long solution(vector<int>& sizes) {
    priority_queue<long long, vector<long long>, greater<long long>> smallest(sizes.begin(), sizes.end());
    long long total = 0;
    while (smallest.size() > 1) {
        long long joined = smallest.top();
        smallest.pop();
        joined += smallest.top();
        smallest.pop();
        total += joined;
        smallest.push(joined);
    }
    return total;
}
