#include <bits/stdc++.h>
using namespace std;

long long solution(vector<int>& homes, int far) {
    vector<int> positions = homes;
    sort(positions.begin(), positions.end());
    long long pairs = 0;
    int left = 0;
    for (int right = 0; right < (int)positions.size(); right++) {
        while (positions[right] - positions[left] > far) left++;
        pairs += right - left;
    }
    return pairs;
}
