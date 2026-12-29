#include <bits/stdc++.h>
using namespace std;

int solution(vector<int>& times, int t) {
    int low = 0, high = (int) times.size() - 1;
    while (low < high) {
        int mid = (low + high) / 2;
        if (times[mid] <= t) {
            low = mid;
        } else {
            high = mid - 1;
        }
    }
    return low;
}
