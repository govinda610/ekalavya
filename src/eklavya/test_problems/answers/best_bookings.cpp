#include <bits/stdc++.h>
using namespace std;

int solution(vector<vector<int>>& requests) {
    vector<vector<int>> sorted_requests = requests;
    sort(sorted_requests.begin(), sorted_requests.end(),
         [](const vector<int>& a, const vector<int>& b) { return a[1] < b[1]; });

    // best[i] is the most money from bookings ending by ends[i].
    vector<int> ends = {0};
    vector<int> best = {0};
    for (const vector<int>& request : sorted_requests) {
        int start = request[0], end = request[1], price = request[2];
        int before = upper_bound(ends.begin(), ends.end(), start) - ends.begin() - 1;
        int value = best[before] + price;
        ends.push_back(end);
        best.push_back(max(best.back(), value));
    }
    return best.back();
}
