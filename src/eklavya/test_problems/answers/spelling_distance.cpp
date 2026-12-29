#include <bits/stdc++.h>
using namespace std;

int solution(string& typed, string& meant) {
    int n = typed.size(), m = meant.size();
    vector<int> two_back(m + 1), previous(m + 1), current(m + 1);
    iota(previous.begin(), previous.end(), 0);
    for (int i = 1; i <= n; i++) {
        current[0] = i;
        for (int j = 1; j <= m; j++) {
            if (typed[i - 1] == meant[j - 1]) {
                current[j] = previous[j - 1];
            } else {
                current[j] = 1 + min({previous[j - 1], previous[j], current[j - 1]});
            }
            if (i > 1 && j > 1 && typed[i - 1] == meant[j - 2] && typed[i - 2] == meant[j - 1]) {
                current[j] = min(current[j], two_back[j - 2] + 1);
            }
        }
        two_back = previous;
        previous = current;
    }
    return previous[m];
}
