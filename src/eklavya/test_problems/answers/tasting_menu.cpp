#include <bits/stdc++.h>
using namespace std;

int solution(vector<int>& kinds, int k) {
    unordered_map<int, int> count;
    int left = 0;
    int best = 0;
    for (int right = 0; right < (int)kinds.size(); right++) {
        count[kinds[right]]++;
        while ((int)count.size() > k) {
            int leaving = kinds[left++];
            if (--count[leaving] == 0) count.erase(leaving);
        }
        best = max(best, right - left + 1);
    }
    return best;
}
