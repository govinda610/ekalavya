#include <bits/stdc++.h>
using namespace std;

long long solution(vector<int>& weights, int size) {
    unordered_map<int, int> seen;
    long long pairs = 0;
    for (int w : weights) {
        int remainder = w % size;
        auto partner = seen.find((size - remainder) % size);
        if (partner != seen.end()) pairs += partner->second;
        seen[remainder]++;
    }
    return pairs;
}
