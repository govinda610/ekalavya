#include <bits/stdc++.h>
using namespace std;

string solution(vector<string>& votes) {
    unordered_map<string, int> count;
    string leader;
    int most = 0;
    for (const string& name : votes) {
        if (++count[name] > most) {
            most = count[name];
            leader = name;
        }
    }
    return leader;
}
