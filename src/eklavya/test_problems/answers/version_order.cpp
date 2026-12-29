#include <bits/stdc++.h>
using namespace std;

vector<int> version_key(const string& version) {
    vector<int> numbers;
    istringstream input(version);
    string part;
    while (getline(input, part, '.')) numbers.push_back(stoi(part));
    while (!numbers.empty() && numbers.back() == 0) numbers.pop_back();
    return numbers;
}

vector<string> solution(vector<string>& versions) {
    vector<pair<vector<int>, string>> keyed;
    for (const string& version : versions) keyed.push_back({version_key(version), version});
    stable_sort(keyed.begin(), keyed.end(),
                [](const auto& a, const auto& b) { return a.first < b.first; });

    vector<string> sorted_versions;
    for (const auto& entry : keyed) sorted_versions.push_back(entry.second);
    return sorted_versions;
}
