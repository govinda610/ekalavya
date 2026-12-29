#include <bits/stdc++.h>
using namespace std;

double sum_of_squares(const array<long long, 10>& counts) {
    long long sum = 0;
    for (long long count : counts) sum += count * count;
    return sum;
}

vector<double> solution(vector<double>& x, vector<int>& y) {
    int n = x.size();
    vector<int> order(n);
    iota(order.begin(), order.end(), 0);
    sort(order.begin(), order.end(), [&](int a, int b) { return x[a] < x[b]; });

    array<long long, 10> left{}, right{};
    for (int label : y) right[label]++;

    vector<double> best;
    for (int k = 1; k < n; k++) {
        int i = order[k - 1];
        left[y[i]]++;
        right[y[i]]--;
        if (x[order[k]] == x[i]) continue;
        double value = (k - sum_of_squares(left) / k + (n - k) - sum_of_squares(right) / (n - k)) / n;
        if (best.empty() || value < best[1] - 1e-9) best = {x[i], value};
    }
    return best;
}
