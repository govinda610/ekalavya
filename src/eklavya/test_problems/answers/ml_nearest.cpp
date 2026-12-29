#include <bits/stdc++.h>
using namespace std;

vector<int> solution(vector<vector<double>>& points, vector<int>& labels, vector<vector<double>>& queries, int k) {
    vector<int> answers;
    for (const vector<double>& query : queries) {
        vector<pair<double, int>> distances;  // {squared distance, position}
        for (int i = 0; i < (int)points.size(); i++) {
            double squared = 0;
            for (size_t d = 0; d < query.size(); d++) {
                double gap = points[i][d] - query[d];
                squared += gap * gap;
            }
            distances.push_back({squared, i});
        }
        sort(distances.begin(), distances.end());

        map<int, int> votes;
        for (int i = 0; i < k; i++) votes[labels[distances[i].second]]++;
        int winner = 0, most = 0;
        for (auto [label, count] : votes) {
            if (count > most) {
                winner = label;
                most = count;
            }
        }
        answers.push_back(winner);
    }
    return answers;
}
