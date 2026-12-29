#include <bits/stdc++.h>
using namespace std;

vector<int> solution(vector<int>& a, vector<int>& b) {
    vector<int> out;
    size_t i = 0, j = 0;
    while (i < a.size() && j < b.size()) {
        if (a[i] < b[j]) {
            out.push_back(a[i]);
            i++;
        } else if (a[i] > b[j]) {
            out.push_back(b[j]);
            j++;
        } else {
            i++;
            j++;
        }
    }
    return out;
}
