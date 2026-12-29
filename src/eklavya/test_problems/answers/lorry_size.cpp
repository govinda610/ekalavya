#include <bits/stdc++.h>
using namespace std;

int trips_needed(const vector<int>& weights, int capacity) {
    int trips = 1;
    int load = 0;
    for (int w : weights) {
        if (load + w > capacity) {
            trips++;
            load = 0;
        }
        load += w;
    }
    return trips;
}

int solution(vector<int>& weights, int trips) {
    int low = *max_element(weights.begin(), weights.end());
    int high = accumulate(weights.begin(), weights.end(), 0);  // at most 10^9
    while (low < high) {
        int mid = low + (high - low) / 2;
        if (trips_needed(weights, mid) <= trips) {
            high = mid;
        } else {
            low = mid + 1;
        }
    }
    return low;
}
