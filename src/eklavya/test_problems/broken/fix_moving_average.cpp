#include <bits/stdc++.h>
using namespace std;

vector<double> solution(vector<int>& values, int k) {
    vector<double> out;
    for (int i = 0; i < (int) values.size() - k; i++) {
        int total = 0;
        for (int j = i; j < i + k; j++) {
            total += values[j];
        }
        out.push_back(total / k);
    }
    return out;
}
