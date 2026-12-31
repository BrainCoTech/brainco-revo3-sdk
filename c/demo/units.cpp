#include <revo3/revo3.hpp>
#include <cstdio>

int main() {
  using namespace revo3::units;
  for (float scale : {0.f, 1.f, 2.f}) {
    const float radians = deg_to_rad(scale * 45);
    const float speed = rpm_to_rad_s(scale * 30);
    const float current = ma_to_a(scale * 500);
    std::printf("%.2f deg = %.6f rad, %.2f rpm = %.6f rad/s, %.2f mA = %.3f A\n",
                rad_to_deg(radians), radians, rad_s_to_rpm(speed), speed,
                a_to_ma(current), current);
  }
}
