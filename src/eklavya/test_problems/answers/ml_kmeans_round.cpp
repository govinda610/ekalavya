#include <bits/stdc++.h>
using namespace std;

int nearest_centre(const vector<double>& point, const vector<vector<double>>& centres) {
    int best = 0;
    double best_distance = numeric_limits<double>::infinity();
    for (int i = 0; i < (int)centres.size(); i++) {
        double distance = 0;
        for (size_t d = 0; d < point.size(); d++) {
            double gap = point[d] - centres[i][d];
            distance += gap * gap;
        }
        if (distance < best_distance) {
            best = i;
            best_distance = distance;
        }
    }
    return best;
}

vector<vector<double>> solution(vector<vector<double>>& points, vector<vector<double>>& centres, int rounds) {
    vector<vector<double>> current = centres;
    size_t dimensions = points[0].size();
    for (int round = 0; round < rounds; round++) {
        vector<vector<double>> sums(current.size(), vector<double>(dimensions, 0.0));
        vector<int> counts(current.size(), 0);
        for (const vector<double>& point : points) {
            int c = nearest_centre(point, current);
            counts[c]++;
            for (size_t d = 0; d < dimensions; d++) sums[c][d] += point[d];
        }
        vector<vector<double>> moved = current;
        for (size_t c = 0; c < current.size(); c++) {
            if (counts[c] == 0) continue;
            for (size_t d = 0; d < dimensions; d++) moved[c][d] = sums[c][d] / counts[c];
        }
        if (moved == current) break;
        current = moved;
    }
    return current;
}
