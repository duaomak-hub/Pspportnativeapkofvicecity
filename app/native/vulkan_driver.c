#include <stddef.h>

/* The custom Vulkan driver support of the bundled SDL2 is turned off by
 * scripts/setup.sh. The graphics engine still asks for the name of the driver,
 * NULL means that the driver of the device is used. */
const char *Android_Custom_Vulkan_Driver_In_Use(void)
{
    return NULL;
}
