idf_component_register(SRCS "main.c"
                       INCLUDE_DIRS "."
                       REQUIRES nvs_flash esp_wifi esp_netif esp_event esp_timer json driver)

# idf.py -B build_przekaznik -DPRZEKAZNIK=1 build  ->  ten sam kod w trybie przekaźnika mesh
if(PRZEKAZNIK)
    target_compile_definitions(${COMPONENT_LIB} PRIVATE TRYB_PRZEKAZNIK=1)
endif()

# idf.py -B build_staly -DSTALY_RODZIC=1 build  ->  węzeł B łączy się tylko przez przekaźnik (skoki: 2)
if(STALY_RODZIC)
    target_compile_definitions(${COMPONENT_LIB} PRIVATE STALY_RODZIC_PRZEKAZNIK=1)
endif()
