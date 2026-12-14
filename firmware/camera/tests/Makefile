# Host tests for the camera firmware's plain-C++ parts. Run: make -C firmware/camera/tests
CXX ?= g++
test: test_offline_queue test_field_safety
	./test_offline_queue
	./test_field_safety
test_offline_queue: test_offline_queue.cpp ../agribot_camera/offline_queue.h
	$(CXX) -std=c++17 -Wall -Wextra -Werror -fsanitize=address,undefined -g -o $@ test_offline_queue.cpp
test_field_safety: test_field_safety.cpp ../agribot_camera/field_safety.h
	$(CXX) -std=c++17 -Wall -Wextra -Werror -fsanitize=address,undefined -g -o $@ test_field_safety.cpp
clean:
	rm -f test_offline_queue test_field_safety
.PHONY: test clean
