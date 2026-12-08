use work.skhd_basic_pkg.all;

package skhd_skmap_recipe_functions_pkg is

  function skmap_recipe_clog2(x : natural) return natural;
  function skmap_recipe_cdiv(n : natural; d : natural) return natural;
  -- $max / $min of the recipes, the larger / smaller of the two values.
  -- integer (not natural), a derived constant can be signed (eg -1*INT_2)
  function skmap_recipe_max(a : integer; b : integer) return integer;
  function skmap_recipe_min(a : integer; b : integer) return integer;

end package;

package body  skhd_skmap_recipe_functions_pkg is

  function skmap_recipe_clog2(x : natural) return natural is
  begin
    return ceil_log2(x);
  end function;

  function skmap_recipe_cdiv(n : natural; d : natural) return natural is
  begin
    return ceil_div(n, d);
  end function;

  function skmap_recipe_max(a : integer; b : integer) return integer is
  begin
    if a > b then
      return a;
    else
      return b;
    end if;
  end function;

  function skmap_recipe_min(a : integer; b : integer) return integer is
  begin
    if a < b then
      return a;
    else
      return b;
    end if;
  end function;
  
end package body;


