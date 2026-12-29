#include <bits/stdc++.h>
using namespace std;

vector<string> solution(vector<string>& log, int limit) {
    unordered_map<string, deque<int>> recent;
    set<string> too_fast;
    for (const string& line : log) {
        istringstream input(line);
        int time;
        string user;
        input >> time >> user;

        deque<int>& times = recent[user];
        times.push_back(time);
        while (times.front() <= time - 60) times.pop_front();
        if ((int)times.size() > limit) too_fast.insert(user);
    }
    return vector<string>(too_fast.begin(), too_fast.end());
}
