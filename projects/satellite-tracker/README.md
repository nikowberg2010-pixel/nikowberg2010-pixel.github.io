# Satellite Tracker

A Python and Flask app that fetches current two line element orbital data from
CelesTrak, propagates it with the SGP4 model, plots the next three hours of
ground track, and predicts passes above 10 degrees for an observer location.
The default observer is Chantilly, Virginia.

Run on Windows by double clicking `run_windows.bat`, then open
http://127.0.0.1:5002 if the browser does not open. Live data needs internet.

Experiments to make it yours:
1. Add a satellite you care about by NORAD catalogue number.
2. Go outside for a predicted ISS pass and compare the prediction with reality.
3. Use the pass compass directions to find it in the sky, then check them.
4. Explain why old TLE data becomes inaccurate.

Resume bullet after you run and change it: Built a Python satellite tracker
using live CelesTrak orbital data and SGP4 propagation to plot ground tracks
and predict visible passes.

Changelog:
- 2026-12-23 pass compass directions: current position and each predicted
  pass now include azimuth in degrees and a 16 point compass direction for
  where it rises above 10 degrees, where it peaks, and where it sets, so you
  know where to look. Bearing uses the same spherical Earth model as the
  elevation calculation.
- 2026-12-23 slant range: current position now includes straight line
  distance from the observer to the satellite in km, and each predicted
  pass includes its closest distance at peak elevation, on the same
  spherical Earth model as elevation. Overhead the distance equals the
  altitude; near the horizon it is several times larger, which is why low
  passes look dimmer.
Dec 23 update: each predicted pass gets a quality rating and duration from its peak elevation. Geometry only, clouds and sunlight still decide visibility.
Dec 23 update: Doppler shift estimate for a chosen downlink frequency, defaulting to the ISS amateur voice downlink at 145.8 MHz. Current position shows the shift in kHz and whether the satellite is approaching or receding, and each pass shows the swing from rise to set, positive while approaching and negative while receding. Range rate comes from a 60 second central difference of slant range.
Dec 23 update: horizon footprint. Current position now includes horizon footprint radius, horizon central angle, and the share of Earth surface in view from that altitude, on a spherical Earth model with radius 6371 km, ignoring terrain and refraction. From ISS altitude near 420 km the footprint radius is about 2252 km, yet that is only about 3.09 percent of the surface, which is why constellations need many satellites.
Dec 23 update: Earth shadow check. Current position and each predicted pass peak now report whether the satellite is sunlit, in Earth shadow, or near the shadow edge, with a signed shadow margin in km (positive inside the shadow, negative clear of it). It uses a low precision Sun direction and a cylindrical shadow on the same spherical Earth model as elevation, and calls anything within 50 km of the edge too close to call instead of guessing, because the real shadow has a penumbra. A satellite overhead Chantilly at 420 km at midnight Eastern on Dec 23 sits about 4548 km inside the shadow, so that pass would be invisible even directly overhead, while at 6 PM Eastern the same overhead satellite is still sunlit past the shadow edge, which is exactly when passes are easiest to see.
Dec 23 update: orbital period estimate. Current position now includes an orbital period, orbits per day, and ground track shift per orbit, computed from altitude alone with Kepler third law and labeled as a circular orbit estimate, since real orbits here are near circular but not exact. At ISS altitude near 420 km that gives about 92.8 minutes per orbit, 15.51 orbits per day, and a ground track shifting about 23.3 degrees west each orbit as Earth rotates under it, which is why pass times do not repeat the next day. At geostationary altitude the same formula gives one sidereal day and a full 360 degree shift, so the satellite hangs over one longitude.
Dec 23 update: twilight visibility verdict. Current position and each predicted pass peak now also report the Sun elevation above your horizon, your sky darkness band (daylight, civil, nautical or astronomical twilight, or night), and a likely visible verdict that combines all three geometry conditions: above your horizon, sunlit rather than in Earth shadow, and your sky dark enough for contrast, taken as the Sun at least 6 degrees below your horizon. Estimate only: clouds, haze, satellite size and light pollution still decide a real sighting, and a radio pass works in full daylight even when the verdict says not visible. For a satellite overhead Chantilly at 420 km on Dec 23, noon Eastern has the Sun 27.6 degrees up so a sunlit satellite is still too washed out to see, 6 PM Eastern has the Sun 12.8 degrees down with the satellite still sunlit so it is likely visible, and midnight has the darkest sky of all but the satellite is in Earth shadow, which is why the best passes cluster around dusk and dawn.
Dec 23 update: sub-satellite point. Current position now also reports the point on Earth directly below the satellite, formatted with hemispheres, plus the great circle ground distance from you to that point and whether it is nearly overhead. Each predicted pass reports the same at peak. Ground distance is not slant range: a satellite 420 km up can have its ground point thousands of km away, which is why it sits low on the horizon. Synthetic checks: directly over Chantilly formats as 38.9 degrees N, 77.4 degrees W with 0 km ground distance, ten degrees of latitude north is about 1112 km away on the ground, and the antipode is about 20015 km. Spherical Earth model, same as elevation and slant range.
Dec 23 update: eclipse fraction per orbit. Current position now also estimates what share of each orbit the satellite spends in Earth shadow, in percent and minutes per orbit, plus the orbit beta angle (the Sun angle out of the orbit plane, from the TLE inclination and node) and an eclipse season verdict. The shadow check already said whether it is dark right now, and this is the number behind it, the one that sizes batteries on a real spacecraft. Synthetic checks at ISS altitude near 420 km: with the Sun in the orbit plane about 38.7 percent of each orbit is darkness, roughly 36.0 minutes, and tilting beta to 60 degrees cuts that to about 25.7 percent, while past roughly 70 degrees of beta the satellite misses the shadow entirely and stays sunlit all the way around. At geostationary altitude the share is only about 4.8 percent but each eclipse still lasts about 69 minutes. Estimate only: circular orbit and a cylindrical shadow with no penumbra, same model as the shadow check, and if the TLE plane cannot be read it reports the labeled maximum for the altitude instead of guessing.
Dec 23 update: signal light time. Current position now also reports how long a radio signal takes to reach the satellite and back, in milliseconds, from slant range over the speed of light, and each predicted pass reports the round trip delay at peak elevation where the satellite is closest. Synthetic checks: directly overhead at ISS altitude near 420 km the delay is about 1.4 ms one way and 2.8 ms round trip, effectively instant, which is why ISS voice contacts feel live. Near the horizon the same satellite is over 2000 km away in slant range, so the delay grows several times over even though the altitude never changed. At geostationary distance near 35786 km it is about 119 ms one way and roughly a quarter second round trip, the familiar satellite link pause, set by the speed of light rather than the equipment.
