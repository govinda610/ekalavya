#include <bits/stdc++.h>
using namespace std;

int solution(vector<int>& times, int t) {
    int low = 0;
    int high = times.size();
    while (low < high) {
        int mid = low + (high - low) / 2;
        if (times[mid] < t) {
            low = mid + 1;
        } else {
            high = mid;
        }
    }
    return low;
}
