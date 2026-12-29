#include <bits/stdc++.h>
using namespace std;

vector<double> solution(vector<int>& values, int k) {
    vector<double> averages;
    long long total = 0;
    for (int i = 0; i < (int)values.size(); i++) {
        total += values[i];
        if (i >= k) total -= values[i - k];
        if (i >= k - 1) averages.push_back(static_cast<double>(total) / k);
    }
    return averages;
}
