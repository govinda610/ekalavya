#include <bits/stdc++.h>
using namespace std;

double solution(vector<int>& truth, vector<int>& predicted) {
    unordered_map<int, int> appearances;  // real count + predicted count
    unordered_map<int, int> hits;
    for (size_t i = 0; i < truth.size(); i++) {
        appearances[truth[i]]++;
        appearances[predicted[i]]++;
        if (truth[i] == predicted[i]) hits[truth[i]]++;
    }
    double total = 0;
    for (auto [label, count] : appearances) {
        total += 2.0 * hits[label] / count;
    }
    return total / appearances.size();
}
