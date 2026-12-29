#include <bits/stdc++.h>
using namespace std;

vector<double> solution(vector<string>& column) {
    vector<double> known;
    for (const string& entry : column) {
        if (entry != "?") known.push_back(stod(entry));
    }
    sort(known.begin(), known.end());
    int count = known.size();
    double median = (known[(count - 1) / 2] + known[count / 2]) / 2;

    vector<double> values;
    for (const string& entry : column) {
        values.push_back(entry == "?" ? median : stod(entry));
    }
    double mean = accumulate(values.begin(), values.end(), 0.0) / values.size();
    double squares = 0;
    for (double v : values) squares += (v - mean) * (v - mean);
    double deviation = sqrt(squares / values.size());

    for (double& v : values) v = deviation < 1e-12 ? 0.0 : (v - mean) / deviation;
    return values;
}
