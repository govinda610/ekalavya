#include <bits/stdc++.h>
using namespace std;

vector<int> solution(vector<int>& levels, int k) {
    deque<int> falling;  // positions whose levels go down from front to back
    vector<int> loudest;
    for (int i = 0; i < (int)levels.size(); i++) {
        while (!falling.empty() && levels[falling.back()] <= levels[i]) falling.pop_back();
        falling.push_back(i);
        if (falling.front() == i - k) falling.pop_front();
        if (i >= k - 1) loudest.push_back(levels[falling.front()]);
    }
    return loudest;
}
