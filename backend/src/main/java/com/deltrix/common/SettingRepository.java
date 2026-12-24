package com.deltrix.common;

import org.springframework.data.jpa.repository.JpaRepository;

/** Spring Data repository for runtime settings key-value pairs. */
public interface SettingRepository extends JpaRepository<Setting, String> {
}
