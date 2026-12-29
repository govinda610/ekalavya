#include <bits/stdc++.h>
using namespace std;

vector<double> solution(vector<vector<double>>& rows, vector<int>& y, double rate, int steps) {
    int n = rows.size(), features = rows[0].size();
    vector<double> weights(features, 0.0);
    double bias = 0;
    for (int step = 0; step < steps; step++) {
        vector<double> weight_gradient(features, 0.0);
        double bias_gradient = 0;
        for (int i = 0; i < n; i++) {
            double z = bias;
            for (int j = 0; j < features; j++) z += weights[j] * rows[i][j];
            double error = 1 / (1 + exp(-z)) - y[i];
            for (int j = 0; j < features; j++) weight_gradient[j] += error * rows[i][j];
            bias_gradient += error;
        }
        for (int j = 0; j < features; j++) weights[j] -= rate * weight_gradient[j] / n;
        bias -= rate * bias_gradient / n;
    }
    weights.push_back(bias);
    return weights;
}
